"""Derive a replay schedule from a TLC counterexample.

A mapping is JSON {"actions": {"<TLA+ action>": ["<point>", ...]}}: the
schedule points, in order, that each action of the model passes in the
kernel or the trigger. An action that passes no point maps to []. Every
action in the trace must be mapped.

The schedule is the concatenation, over the trace's steps after the initial
state, of each action's points. It is written to records/schedules/<id>/,
so a replay that uses it can be traced back to the TLC call that found the
counterexample.
"""

import json
from pathlib import Path

from .case import Case
from .ledger import Ledger, sha256


def derive(run: Path, tlc_id: str, mapping: Path, timeout_ms: int) -> dict:
    case = Case(run)
    ledger = Ledger(case.run)
    calls = {c["id"]: c for c in ledger.calls()}
    rid = ledger.start("schedule", {"from": tlc_id, "mapping": str(mapping),
                                    "timeout_ms": timeout_ms}, {"mapping": mapping})
    out = case.records / "schedules" / rid
    out.mkdir(parents=True)
    (out / "mapping.json").write_text(mapping.read_text())
    result = {"id": rid, "from": tlc_id}
    src = calls.get(tlc_id)
    if not src or src["tool"] != "tlc" or src.get("result", {}).get("outcome") != "violation":
        result["error"] = f"{tlc_id} is not a TLC call that found a violation"
        ledger.end(rid, "failed", result)
        return result
    actions = json.loads(mapping.read_text())["actions"]
    trace = json.loads(Path(src["result"]["trace"]).read_text())
    steps_of = [s["action"] for s in trace if s["action"] != "<Initial predicate>"]
    unmapped = sorted({a for a in steps_of if a not in actions})
    if unmapped:
        result["error"] = f"actions in the trace without a mapping: {', '.join(unmapped)}"
        ledger.end(rid, "failed", result)
        return result
    steps = [point for a in steps_of for point in actions[a]]
    path = out / "schedule.json"
    path.write_text(json.dumps({"steps": steps, "timeout_ms": timeout_ms}, indent=2) + "\n")
    result.update(schedule=str(path), schedule_sha256=sha256(path), steps=steps)
    ledger.end(rid, "ok", result)
    return result
