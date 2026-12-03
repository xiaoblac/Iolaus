"""Collect kernel traces for conformance checking (K5).

The guest turns on Iolaus tracing (/sys/kernel/debug/iolaus/trace), so every
schedule point reached is recorded with its object key and nothing waits. It
runs the trigger --runs times, clearing the events before each run, and
dumps them after it. No schedule is armed: the kernel interleaves freely.

Each run's events are split by object key into slices: the sequence of
point names reached for one object (key 0 for points given no object).
A slice is what one instance of the modeled protocol did, so give every
point of one instance the same key, for example the address of the object
whose protocol the model describes.

Output: records/traces/<id>/run-<n>/events.txt, slices.json
({"<run>/<key>": [point names in order]}) and the oracle's reports, since a
trace run may also hit a bug.
"""

import json
import shutil
from pathlib import Path

from . import oracle
from .case import Case
from .ledger import Ledger
from .replay import DBG, compile_trigger
from .vm import VM


def parse_events(events: str) -> list:
    """events.txt lines are "seq ts cpu pid comm kind step obj name". comm may
    contain spaces; point names may not, so the last four fields are split
    from the right."""
    out = []
    for line in events.splitlines():
        head = line.split(" ", 4)
        if len(head) < 5:
            continue
        tail = head[4].rsplit(" ", 4)
        if len(tail) < 5:
            continue
        comm, kind, step, obj, name = tail
        out.append({"seq": int(head[0]), "ts": int(head[1]), "cpu": int(head[2]),
                    "pid": int(head[3]), "comm": comm, "kind": kind, "step": int(step),
                    "obj": obj, "name": name})
    return out


def split(events: str) -> dict:
    """events.txt -> {key: [names]}, in event order, for E (traced) events."""
    slices = {}
    for e in parse_events(events):
        if e["kind"] == "E":
            slices.setdefault(e["obj"], []).append(e["name"])
    return slices


def collect(run: Path, build: str, trigger: Path, trigger_args: list, runs: int,
            timeout: int, cpus: int, cmdline: str) -> dict:
    case = Case(run)
    bdir = case.records / "builds" / build
    if not (bdir / "bzImage").exists():
        raise SystemExit(f"no bzImage for build {build}; see `iolaus ledger`")
    ledger = Ledger(case.run)
    rid = ledger.start("trace", {"build": build, "trigger": str(trigger),
                                 "trigger_args": trigger_args, "runs": runs, "timeout": timeout,
                                 "cpus": cpus, "cmdline": cmdline},
                       {"bzImage": bdir / "bzImage", "trigger": trigger})
    out = case.records / "traces" / rid
    out.mkdir(parents=True)
    shutil.copy(trigger, out / trigger.name)
    result = {"id": rid, "build": build, "dir": str(out)}
    err = compile_trigger(trigger, out / "trigger")
    if err:
        result["error"] = err
        ledger.end(rid, "failed", result)
        return result

    slices, dropped, console = {}, 0, out / "console.log"
    try:
        with VM(bdir / "bzImage", case.image, case.image_key, console,
                cpus=cpus, cmdline=cmdline) as vm:
            vm.wait_ssh()
            vm.run(f"mountpoint -q {DBG} || mount -t debugfs none {DBG}", timeout=30)
            vm.put(out / "trigger", "/root/trigger")
            vm.run(f"echo 1 > {DBG}/iolaus/trace", timeout=30)
            args = " ".join(f"'{a}'" for a in trigger_args)
            for n in range(1, runs + 1):
                rdir = out / f"run-{n}"
                rdir.mkdir()
                vm.run(f"echo 1 > {DBG}/iolaus/clear", timeout=30)
                t = vm.run(f"cd /root && timeout {timeout} ./trigger {args}", timeout=timeout + 60)
                (rdir / "trigger.out").write_bytes(t.stdout + b"\n--- stderr ---\n" + t.stderr)
                ev = vm.run(f"cat {DBG}/iolaus/events", timeout=120)
                st = vm.run(f"cat {DBG}/iolaus/status", timeout=30).stdout.decode()
                (rdir / "events.txt").write_bytes(ev.stdout)
                dropped += int(st.split("dropped=")[1].split()[0]) if "dropped=" in st else 0
                for key, names in split(ev.stdout.decode(errors="replace")).items():
                    slices[f"{n}/{key}"] = names
    except (RuntimeError, TimeoutError) as e:
        result["error"] = str(e)

    (out / "slices.json").write_text(json.dumps(slices, indent=2))
    reports = oracle.console_reports(case.report_tool, console.read_text(errors="replace")) \
        if console.exists() else []
    (out / "reports.json").write_text(json.dumps(reports, indent=2))
    result.update(slices=str(out / "slices.json"),
                  slice_lengths={k: len(v) for k, v in slices.items()},
                  dropped=dropped,
                  reports=[{"type": r["report_type"], "title": r["title"]} for r in reports])
    if dropped:
        result["error"] = f"{dropped} events dropped (event buffer full); traces are incomplete"
    ledger.end(rid, "failed" if "error" in result else "ok", result)
    return result
