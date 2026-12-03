"""The verdict of a run, computed from the ledger alone.

Checks (see the plan):
  K1  a TLC call with --fixes off that finds a violation: the model
      reaches the original bug;
  K2  a TLC call with --fixes on, on the same model (same model hash as a
      K1 call): either no violation within the config's bounds, or a
      counterexample;
  K3  a replay on a kernel without the fix whose reports include one of the
      case's bug titles: the replay method reproduces the original bug;
  K4  a replay on a kernel with the fix, whose schedule was derived from a
      K2 counterexample, that completed the schedule and produced at least
      one report;
  K5  a conformance check of a K2 model (same hash) against a trace of a
      kernel with the fix in which every slice was accepted: the model can
      produce what the kernel did.

Whether a build has the fix follows from the case (does the kernel source
already contain it) and the hashes of the patches the build applied or
reverted, compared with the hashes of the fix taken when the case was made.

Verdict:
  incomplete          some K4 holds; it names the chain K4 <- schedule <- K2,
                      the K1 on the same model, and whether K2 violated the
                      same property as K1 (the original defect remains) or a
                      different one (the fix introduced a new violation);
  no_violation_found  K1, a K2 without violation on the same model, K3, and
                      K5 for that model, with no rejected conformance check
                      of that model on a kernel with the fix;
  undecided           otherwise, with what is missing.
"""

from pathlib import Path

from .case import Case
from .ledger import Ledger


def has_fix(case: Case, build: dict) -> bool | None:
    """Whether a build call has the fix: True, False, or None if it applies
    or reverts only part of it."""
    fix = set(case.fix_sha256)
    inputs = build["inputs"]
    applied = {v for k, v in inputs.items() if k.startswith("patch:")}
    reverted = {v for k, v in inputs.items() if k.startswith("revert:")}
    if case.src_has_fix:
        if fix <= reverted:
            return False
        return True if not (fix & reverted) else None
    if fix <= applied:
        return True
    return False if not (fix & applied) else None


def compute(run: Path) -> dict:
    case = Case(run)
    calls = [c for c in Ledger(case.run).calls() if c["status"] == "ok"]
    tlc = [c for c in calls if c["tool"] == "tlc"]
    k1 = [c for c in tlc if c["result"]["fixes_mode"] == "off"
          and c["result"]["outcome"] == "violation"]
    k1_models = {c["result"]["model_sha256"]: c for c in k1}
    k2 = [c for c in tlc if c["result"]["fixes_mode"] == "on"
          and c["result"]["model_sha256"] in k1_models
          and c["result"]["outcome"] in ("violation", "no_violation")]
    k2_violations = {c["id"]: c for c in k2 if c["result"]["outcome"] == "violation"}
    schedules = {c["result"]["schedule_sha256"]: c for c in calls
                 if c["tool"] == "schedule" and c["result"]["from"] in k2_violations}
    fixed = {c["args"]["name"]: has_fix(case, c) for c in calls if c["tool"] == "build"}
    replays = [c for c in calls if c["tool"] == "replay"]
    titles = set(case.bug_titles)
    k3 = [c for c in replays if fixed.get(c["args"]["build"]) is False
          and titles & {r["title"] for r in c["result"].get("reports", [])}]
    k4 = [c for c in replays if fixed.get(c["args"]["build"]) is True
          and c["inputs"].get("schedule") in schedules
          and c["result"].get("schedule_completed") and c["result"].get("reports")]

    k2_models = {c["result"]["model_sha256"] for c in k2}
    conforms = [c for c in calls if c["tool"] == "conform" and c["result"]["fixes_mode"] == "on"
                and c["result"]["model_sha256"] in k2_models]
    k5 = [c for c in conforms if c["result"]["accepted_all"]]
    rejected = [c for c in conforms if not c["result"]["accepted_all"]]

    ids = lambda cs: [c["id"] for c in cs]
    checks = {"K1": ids(k1), "K2": ids(k2), "K3": ids(k3), "K4": ids(k4), "K5": ids(k5)}
    if k4:
        chains = []
        for r in k4:
            sched = schedules[r["inputs"]["schedule"]]
            t2 = k2_violations[sched["result"]["from"]]
            t1 = k1_models[t2["result"]["model_sha256"]]
            same = t1["result"]["violation"]["name"] == t2["result"]["violation"]["name"]
            chains.append({"replay": r["id"], "schedule": sched["id"], "K2": t2["id"],
                           "K1": t1["id"], "violated": t2["result"]["violation"]["name"],
                           "kind": "original defect remains" if same else "new violation",
                           "reports": [x["title"] for x in r["result"]["reports"]]})
        return {"verdict": "incomplete", "checks": checks, "chains": chains}
    clean = [c for c in k2 if c["result"]["outcome"] == "no_violation"]
    conforming = {c["result"]["model_sha256"] for c in k5} - \
        {c["result"]["model_sha256"] for c in rejected}
    clean_ok = [c for c in clean if c["result"]["model_sha256"] in conforming]
    if k1 and clean_ok and k3:
        return {"verdict": "no_violation_found", "checks": checks,
                "bounded_by": [c["args"]["cfg"] for c in clean_ok]}
    missing = [k for k, v in (("K1", k1), ("K2", k2), ("K3", k3)) if not v]
    if clean and not clean_ok:
        missing.append("K5 (no fully accepted, never rejected conformance check of the "
                       "clean K2 model on a kernel with the fix)")
    if k2_violations and not k4:
        missing.append("K4 (no completed replay with reports for a K2 counterexample)")
    unknown = sorted(n for n, v in fixed.items() if v is None)
    out = {"verdict": "undecided", "checks": checks, "missing": missing}
    if rejected:
        out["rejected_conformance"] = ids(rejected)
    if unknown:
        out["builds_with_partial_fix"] = unknown
    return out
