"""Trace conformance (K5): can the model produce what the kernel did?

For every slice of a trace (trace.py), Iolaus generates a wrapper module
around the model:

    IolausInit == Init /\\ iolausPos = 0
    IolausNext == /\\ Next
                  /\\ vars' /= vars                       \\* a real step
                  /\\ the points of iolausEv' are the next ones of the slice
                  /\\ iolausPos' = iolausPos + Len(iolausEv')

and asks TLC for a state with iolausPos = Len(slice), as a violation of
IolausNotConsumed. If TLC finds one, the model can produce the slice. If not,
the slice is rejected, and a binary search over prefixes finds how far the
model gets and at which event it is stuck.

The model must define Init, Next and vars, and set iolausEv in every step
(see schedule.py). The wrapper and the acceptance condition belong to
Iolaus, not to the model.

Which FIX_* setting to check with follows from the traced build: the model
with every fix on for a kernel with the fix, off for a kernel without it. If
the case has no fix, the config is used as is.
"""

import json
from pathlib import Path

from .case import Case
from .ledger import Ledger
from .tlc import outcome, run_tlc, snapshot
from .verdict import has_fix

CFG_KEYWORDS = {"CONSTANT", "CONSTANTS", "INIT", "NEXT", "SPECIFICATION", "INVARIANT",
                "INVARIANTS", "PROPERTY", "PROPERTIES", "CONSTRAINT", "CONSTRAINTS",
                "ACTION_CONSTRAINT", "ACTION_CONSTRAINTS", "SYMMETRY", "VIEW",
                "CHECK_DEADLOCK", "POSTCONDITION", "ALIAS"}


def constants_of(cfg: str) -> str:
    """The CONSTANT(S) sections of a TLC config, verbatim."""
    keep, section = [], None
    for line in cfg.splitlines():
        code = line.split("\\*")[0].strip()
        if not code:
            continue
        word = code.split()[0]
        if word in CFG_KEYWORDS:
            section = word
        if section in ("CONSTANT", "CONSTANTS"):
            keep.append(line)
    return "\n".join(keep)


def _tla_string(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def wrapper(module: str, spec_module: str, events: list) -> str:
    seq = ", ".join(_tla_string(e) for e in events)
    return f"""---- MODULE {module} ----
EXTENDS {spec_module}, Sequences
IolausTrace == << {seq} >>
VARIABLE iolausPos
IolausInit == Init /\\ iolausPos = 0
IolausNext ==
    /\\ Next
    /\\ vars' /= vars
    /\\ iolausPos + Len(iolausEv') <= Len(IolausTrace)
    /\\ \\A i \\in 1..Len(iolausEv') : IolausTrace[iolausPos + i] = iolausEv'[i]
    /\\ iolausPos' = iolausPos + Len(iolausEv')
IolausSpec == IolausInit /\\ [][IolausNext]_<<vars, iolausPos>>
IolausNotConsumed == iolausPos < Len(IolausTrace)
====
"""


class _Checker:
    def __init__(self, case, model, spec_module, constants, scratch, workers, timeout, heap):
        self.case, self.model, self.spec_module = case, model, spec_module
        self.constants, self.scratch = constants, scratch
        self.workers, self.timeout, self.heap = workers, timeout, heap
        self.n = 0

    def accepts(self, events: list) -> tuple:
        """(True/False, or None on a TLC error; path of the TLC output)."""
        self.n += 1
        name = f"IolausTrace_{self.n}"
        (self.model / f"{name}.tla").write_text(wrapper(name, self.spec_module, events))
        (self.model / f"{name}.cfg").write_text(
            f"{self.constants}\nSPECIFICATION IolausSpec\nINVARIANT IolausNotConsumed\n"
            "CHECK_DEADLOCK FALSE\n")
        code, output = run_tlc(self.case.java, self.case.tla2tools, self.model, f"{name}.tla",
                               f"{name}.cfg", self.scratch / name, self.workers,
                               self.timeout, self.heap)
        log = self.model / f"{name}.out"
        log.write_text(output)
        o = outcome(code)
        if o == "violation" and code == 12:
            return True, log
        if o == "no_violation":
            return False, log
        return None, log


def conform(run: Path, trace_id: str, spec: Path, cfg: Path, keys: list, workers: int,
            timeout: int, heap: str) -> dict:
    case = Case(run)
    ledger = Ledger(case.run)
    calls = {c["id"]: c for c in ledger.calls()}
    inputs = {f"tla:{f.name}": f for f in sorted(spec.parent.glob("*.tla"))}
    inputs["cfg"] = cfg
    rid = ledger.start("conform", {"trace": trace_id, "spec": str(spec), "cfg": str(cfg),
                                   "keys": keys, "workers": workers, "timeout": timeout,
                                   "heap": heap}, inputs)
    out = case.records / "conform" / rid
    result = {"id": rid, "trace": trace_id}

    tr = calls.get(trace_id)
    if not tr or tr["tool"] != "trace" or tr["status"] != "ok":
        result["error"] = f"{trace_id} is not a completed trace call"
        ledger.end(rid, "failed", result)
        return result
    build = tr["args"]["build"]
    builds = [c for c in calls.values() if c["tool"] == "build" and c["status"] == "ok"
              and c["args"]["name"] == build]
    if not case.fix_sha256:
        fixes = "as-is"
    else:
        hf = has_fix(case, builds[0])
        if hf is None:
            result["error"] = f"build {build} applies or reverts only part of the fix"
            ledger.end(rid, "failed", result)
            return result
        fixes = "on" if hf else "off"

    model, run_cfg, values, msha = snapshot(spec, cfg, fixes, out / "model")
    result.update(build=build, fixes_mode=fixes, fixes=values, model_sha256=msha)
    if fixes != "as-is" and not values:
        result["error"] = f"{cfg.name} assigns no FIX_* constant, but the case has a fix"
        ledger.end(rid, "failed", result)
        return result

    slices = json.loads(Path(tr["result"]["slices"]).read_text())
    chosen = {k: v for k, v in slices.items() if v and (not keys or k.split("/", 1)[1] in keys)}
    checker = _Checker(case, model, spec.stem, constants_of((model / run_cfg).read_text()),
                       out / "scratch", workers, timeout, heap)
    rows = []
    for key, events in sorted(chosen.items()):
        ok, log = checker.accepts(events)
        row = {"slice": key, "length": len(events), "accepted": ok, "output": str(log)}
        if ok is None:
            row["error"] = f"TLC failed; see {log}"
            rows.append(row)
            break
        if not ok:
            lo, hi = 0, len(events) - 1          # prefix lo is accepted; find the longest
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if checker.accepts(events[:mid])[0]:
                    lo = mid
                else:
                    hi = mid - 1
            row.update(prefix=lo, stuck_at=events[lo])
        rows.append(row)
    result.update(slices=rows, checked=len(rows),
                  rejected=[r["slice"] for r in rows if r["accepted"] is False],
                  accepted_all=bool(rows) and all(r["accepted"] for r in rows))
    if any("error" in r for r in rows):
        result["error"] = next(r["error"] for r in rows if "error" in r)
    elif not rows:
        result["error"] = "no non-empty slice to check"
    ledger.end(rid, "failed" if "error" in result else "ok", result)
    return result
