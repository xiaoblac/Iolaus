"""Replay a thread interleaving on a built kernel.

Inputs:
  - a build from records/builds/<name>/;
  - a trigger program (C source, compiled statically on the host with
    guest/iolaus_user.h on the include path, or a prebuilt static binary);
  - a schedule: JSON {"steps": [point names in order], "timeout_ms": N}.

The guest arms the schedule through /sys/kernel/debug/iolaus/schedule, runs the
trigger, then reads the schedule status and events. With kmemleak, the guest
clears kmemleak before the trigger and scans after it. The serial console
and kmemleak dump go to the oracle.

The result says whether every step passed in order (schedule_completed) and
which reports the kernel printed: every report in the console and one per
kmemleak object, read by kernel_report_tool (see oracle.py). Everything is saved in
records/replays/<id>/ and the call is recorded in the ledger.
"""

import json
import shutil
import subprocess
from pathlib import Path

from . import REPO
from .case import Case
from .ledger import Ledger
from . import oracle
from .vm import VM

DBG = "/sys/kernel/debug"


def _text(b: bytes) -> str:
    return b.decode(errors="replace")


def _status(line: str) -> dict:
    out = {}
    for kv in line.split():
        k, _, v = kv.partition("=")
        out[k] = int(v)
    return out


def compile_trigger(trigger: Path, binary: Path) -> str | None:
    """Build the trigger statically on the host (or copy a prebuilt binary).
    Returns an error message, or None."""
    if trigger.suffix != ".c":
        shutil.copy(trigger, binary)
        return None
    cc = subprocess.run(["gcc", "-static", "-O1", "-g", "-pthread",
                         "-I", str(REPO / "guest"), "-o", str(binary), str(trigger)],
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (binary.parent / "compile.log").write_bytes(cc.stdout)
    return "trigger does not compile:\n" + _text(cc.stdout) if cc.returncode else None


def replay(run: Path, build: str, trigger: Path, trigger_args: list, schedule: Path | None,
           kmemleak: bool, timeout: int, cpus: int, cmdline: str) -> dict:
    case = Case(run)
    bdir = case.records / "builds" / build
    if not (bdir / "bzImage").exists():
        raise SystemExit(f"no bzImage for build {build}; see `iolaus ledger`")
    ledger = Ledger(case.run)
    inputs = {"bzImage": bdir / "bzImage", "trigger": trigger}
    if schedule:
        inputs["schedule"] = schedule
    rid = ledger.start("replay", {"build": build, "trigger": str(trigger),
                                  "trigger_args": trigger_args,
                                  "schedule": str(schedule) if schedule else None,
                                  "kmemleak": kmemleak, "timeout": timeout, "cpus": cpus,
                                  "cmdline": cmdline}, inputs)
    out = case.records / "replays" / rid
    out.mkdir(parents=True)
    shutil.copy(trigger, out / trigger.name)
    steps, timeout_ms = [], None
    if schedule:
        shutil.copy(schedule, out / "schedule.json")
        spec = json.loads(schedule.read_text())
        steps, timeout_ms = spec["steps"], spec.get("timeout_ms")
    result = {"id": rid, "build": build, "dir": str(out)}

    binary = out / "trigger"
    err = compile_trigger(trigger, binary)
    if err:
        result["error"] = err
        ledger.end(rid, "failed", result)
        return result

    console = out / "console.log"
    try:
        with VM(bdir / "bzImage", case.image, case.image_key, console,
                cpus=cpus, cmdline=cmdline) as vm:
            vm.wait_ssh()
            vm.run(f"mountpoint -q {DBG} || mount -t debugfs none {DBG}", timeout=30)
            vm.put(binary, "/root/trigger")
            if kmemleak:
                vm.run(f"echo clear > {DBG}/kmemleak", timeout=60)
            if steps:
                (out / "schedule.txt").write_text("\n".join(steps) + "\n")
                vm.put(out / "schedule.txt", "/root/schedule.txt")
                if timeout_ms:
                    vm.run(f"echo {int(timeout_ms)} > {DBG}/iolaus/timeout_ms", timeout=30)
                arm = vm.run(f"cat /root/schedule.txt > {DBG}/iolaus/schedule", timeout=30)
                if arm.returncode:
                    raise RuntimeError("arming the schedule failed: " + _text(arm.stderr))
            args = " ".join(f"'{a}'" for a in trigger_args)
            t = vm.run(f"cd /root && timeout {timeout} ./trigger {args}", timeout=timeout + 60)
            (out / "trigger.out").write_bytes(t.stdout + b"\n--- stderr ---\n" + t.stderr)
            result["trigger_exit"] = t.returncode
            if steps:
                st = vm.run(f"cat {DBG}/iolaus/status", timeout=60)
                ev = vm.run(f"cat {DBG}/iolaus/events", timeout=60)
                (out / "events.txt").write_bytes(ev.stdout)
                status = _status(_text(st.stdout))
                result["schedule"] = status
                result["schedule_completed"] = (status.get("cursor") == len(steps)
                                                and not status.get("timed_out"))
                result["events"] = str(out / "events.txt")
            if kmemleak:
                vm.run(f"sleep 6; echo scan > {DBG}/kmemleak; sleep 2; echo scan > {DBG}/kmemleak",
                       timeout=180)
                km = vm.run(f"cat {DBG}/kmemleak", timeout=60)
                (out / "kmemleak.txt").write_bytes(km.stdout)
    except (RuntimeError, TimeoutError, subprocess.SubprocessError) as e:
        result["error"] = str(e)

    reports = []
    if console.exists():
        reports += oracle.console_reports(case.report_tool, console.read_text(errors="replace"))
    if (out / "kmemleak.txt").exists():
        reports += oracle.kmemleak_reports(case.report_tool,
                                           (out / "kmemleak.txt").read_text(errors="replace"))
    (out / "reports.json").write_text(json.dumps(reports, indent=2))
    result["reports"] = [{"type": r["report_type"], "title": r["title"]} for r in reports]
    ledger.end(rid, "failed" if "error" in result else "ok", result)
    return result
