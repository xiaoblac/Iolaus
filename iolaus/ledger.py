"""Tool-call ledger of a run.

Every build and replay is recorded in records/ledger.jsonl: a "start" line when
the call begins and an "end" line with its result. Inputs are hashed, and the
tools copy them into the call's record directory, so a record does not change
when the agent later edits its files. Verdicts are computed from this ledger,
not from the agent's report.
"""

import fcntl
import hashlib
import json
import time
from contextlib import contextmanager
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Ledger:
    def __init__(self, run: Path):
        self.dir = run / "records"
        self.path = self.dir / "ledger.jsonl"

    @contextmanager
    def _locked(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.dir / ".ledger.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _append(self, rec: dict) -> None:
        with open(self.path, "a") as f:
            f.write(json.dumps(rec, sort_keys=True) + "\n")

    def start(self, tool: str, args: dict, inputs: dict) -> str:
        """Record the start of a call; returns its id, e.g. replay-0003."""
        with self._locked():
            n = sum(1 for r in self.entries() if r["event"] == "start" and r["tool"] == tool)
            rid = f"{tool}-{n + 1:04d}"
            self._append({
                "id": rid, "event": "start", "tool": tool, "time": time.time(),
                "args": args,
                "inputs": {k: sha256(Path(v)) for k, v in inputs.items()},
            })
        return rid

    def end(self, rid: str, status: str, result: dict) -> None:
        with self._locked():
            self._append({"id": rid, "event": "end", "time": time.time(),
                          "status": status, "result": result})

    def entries(self) -> list:
        if not self.path.exists():
            return []
        with open(self.path) as f:
            return [json.loads(line) for line in f if line.strip()]

    def calls(self) -> list:
        """One dict per call: the start record merged with its end record."""
        calls, by_id = [], {}
        for r in self.entries():
            if r["event"] == "start":
                c = dict(r, status="running")
                del c["event"]
                by_id[r["id"]] = c
                calls.append(c)
            else:
                c = by_id[r["id"]]
                c.update(status=r["status"], result=r["result"], end=r["time"])
        return calls
