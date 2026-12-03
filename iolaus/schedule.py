"""Derive a replay schedule from a TLC counterexample.

Iolaus models follow one convention: a variable iolausEv holds, after each
step, the sequence of schedule points that step passes in the kernel or the
trigger, for example `iolausEv' = <<"reorder:get-pd">>`, and `<<>>` for a
step that passes none. The schedule is the concatenation of iolausEv over
the steps of the counterexample. Trace conformance (conform.py) reads the
same variable, so the schedule and the conformance check cannot disagree on
what a step corresponds to in the kernel.

The schedule is written to records/schedules/<id>/, so a replay that uses it
can be traced back to the TLC call that found the counterexample.
"""

import json
import re
from pathlib import Path

from .case import Case
from .ledger import Ledger, sha256

EV_LINE = re.compile(r"^/\\ iolausEv = (<<.*>>)\s*$", re.M)
STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')


def events_of(state: str) -> list | None:
    """The iolausEv value of one TLC state, or None if the model has none."""
    m = EV_LINE.search(state)
    return STRING.findall(m.group(1)) if m else None


def derive(run: Path, tlc_id: str, timeout_ms: int) -> dict:
    case = Case(run)
    ledger = Ledger(case.run)
    calls = {c["id"]: c for c in ledger.calls()}
    rid = ledger.start("schedule", {"from": tlc_id, "timeout_ms": timeout_ms}, {})
    out = case.records / "schedules" / rid
    out.mkdir(parents=True)
    result = {"id": rid, "from": tlc_id}
    src = calls.get(tlc_id)
    if not src or src["tool"] != "tlc" or src.get("result", {}).get("outcome") != "violation":
        result["error"] = f"{tlc_id} is not a TLC call that found a violation"
        ledger.end(rid, "failed", result)
        return result
    trace = json.loads(Path(src["result"]["trace"]).read_text())
    per_step = [events_of(s["state"]) for s in trace[1:]]
    if any(e is None for e in per_step):
        result["error"] = "the model has no iolausEv variable (see the task statement)"
        ledger.end(rid, "failed", result)
        return result
    steps = [point for e in per_step for point in e]
    path = out / "schedule.json"
    path.write_text(json.dumps({"steps": steps, "timeout_ms": timeout_ms}, indent=2) + "\n")
    result.update(schedule=str(path), schedule_sha256=sha256(path), steps=steps)
    ledger.end(rid, "ok", result)
    return result
