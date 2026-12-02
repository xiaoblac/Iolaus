"""A run directory for one case.

    RUN/
      case.json   kernel source, VM image and key, report tool, config fragments
      configs/    case-specific kernel config fragments
      work/       the agent's workspace: TASK.md, inputs/, its artifacts
      records/    written only by the tools: ledger.jsonl, builds/, replays/
      agent/      the agent session: cfg/, stream.jsonl, stderr.log, meta.json

The agent can write work/ only; records/ is mounted read-only in its sandbox.
"""

import json
import shutil
import time
from pathlib import Path

from . import REPO


class Case:
    def __init__(self, run: Path):
        self.run = Path(run).resolve()
        with open(self.run / "case.json") as f:
            self.data = json.load(f)

    @property
    def kernel_src(self) -> Path:
        return Path(self.data["kernel_src"])

    @property
    def image(self) -> Path:
        return Path(self.data["image"])

    @property
    def image_key(self) -> Path:
        return Path(self.data["image_key"])

    @property
    def report_tool(self) -> Path:
        return Path(self.data["report_tool"])

    @property
    def configs(self) -> list:
        return [self.run / "configs" / c for c in self.data["configs"]]

    @property
    def work(self) -> Path:
        return self.run / "work"

    @property
    def records(self) -> Path:
        return self.run / "records"


def init(run: Path, kernel_src: Path, image: Path, image_key: Path, report_tool: Path,
         inputs: list, configs: list, task: Path | None) -> Case:
    run = Path(run).resolve()
    if run.exists():
        raise SystemExit(f"{run} exists; runs are never overwritten")
    (run / "work" / "inputs").mkdir(parents=True)
    (run / "records").mkdir()
    (run / "configs").mkdir()
    for p in inputs:
        shutil.copy(p, run / "work" / "inputs" / Path(p).name)
    for p in configs:
        shutil.copy(p, run / "configs" / Path(p).name)
    shutil.copy(task or REPO / "iolaus" / "agent" / "task.md", run / "work" / "TASK.md")
    data = {
        "kernel_src": str(Path(kernel_src).resolve()),
        "image": str(Path(image).resolve()),
        "image_key": str(Path(image_key).resolve()),
        "report_tool": str(Path(report_tool).resolve()),
        "configs": [Path(p).name for p in configs],
        "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    with open(run / "case.json", "w") as f:
        json.dump(data, f, indent=2)
    return Case(run)
