# Iolaus

Vetting lifetime and locking fixes in the Linux kernel: decide whether a fix
restores, under every thread interleaving, the object protocol it protects,
and if not, produce a violating execution that reproduces on a real kernel.

An LLM agent does the reasoning: it infers the protocol, models the code, and
writes the replay. This repository provides what the agent's work is checked
with: tools whose calls are recorded in a ledger. The verdict is computed from
that ledger, not from the agent's report.

Status: M1 (replay infrastructure) and M2 (TLC checks, schedules derived from
counterexamples, verdict). Still to come: the kernel semantics library (M3),
trace conformance (M4), and fix-chain selection (M5).

## Layout

```
bin/iolaus                 entry point (python3, standard library only)
iolaus/
  case.py                  run directory of a case
  kbuild.py                cached, incremental kernel builds with patches
  vm.py                    QEMU guest over ssh
  replay.py                arm a schedule, run a trigger, collect reports
  oracle.py                kernel reports via reFuzz's kernel_report_tool
  tlc.py                   TLC on a model snapshot, FIX_* constants on or off
  schedule.py              replay schedule from a TLC counterexample
  verdict.py               K1-K4 and the verdict, from the ledger alone
  ledger.py                tool-call ledger (records/ledger.jsonl)
  agent/runner.py          the agent in a bwrap sandbox
  agent/broker.py          forwards sandboxed tool calls to the host
  agent/task.md            default task statement (goal, tools, deliverable)
kernel/
  iolaus-sched.patch       iolaus_point(name) and its debugfs control
  configs/replay.config    sanitizers and options every replay kernel has
guest/iolaus_user.h        iolaus_point() for trigger programs
tla/                       kernel semantics library (M3), on TLC's library path
tests/                     unit tests; tests/smoke/ end-to-end on v6.14
```

## Requirements

- Python 3.10 or later, bwrap, qemu-system-x86_64 with KVM, gcc (with static
  libc), and the usual kernel build dependencies.
- A syzkaller-style disk image (root over ssh with a key, root on /dev/sda).
- reFuzz's `kernel_report_tool`, which follows syzkaller's Linux reporter.
- Java and `tla2tools.jar` (TLC 2.19 is what the tests use).
- For the agent: the `claude` CLI, and `ANTHROPIC_BASE_URL`,
  `ANTHROPIC_AUTH_TOKEN` and `ANTHROPIC_MODEL` in the environment.

## A run

```
iolaus case init RUN --kernel-src SRC --image IMG --image-key KEY \
    --report-tool kernel_report_tool --tla2tools tla2tools.jar \
    --fix FIX.patch (--src-has-fix | --src-lacks-fix) [--bug-title TITLE]... \
    [--input FILE]... [--config FRAGMENT]... [--task TASK.md]
iolaus agent --run RUN [--timeout SECONDS]
```

`RUN/work/` is the agent's workspace. `RUN/records/` is written only by the
tools: the ledger, `builds/<name>/` and `replays/<id>/`. The agent sees
records/ read-only. In the sandbox, `iolaus build|replay|tlc|schedule|ledger|verdict`
runs on the host through the broker. The fix's hashes are taken when the case
is made, so the verdict knows which builds have the fix whatever the agent
later does to its copy.

Builds and replays can also be run directly on the host:

```
iolaus build  --run RUN --name NAME [--patch P]... [--revert P]... [--config F]... [--jobs 2]
iolaus replay --run RUN --build NAME --trigger T.c [--arg A]... [--schedule S.json] [--kmemleak]
iolaus tlc      --run RUN --spec M.tla --cfg M.cfg --fixes on|off|as-is
iolaus schedule --run RUN --from TLC_ID --mapping MAPPING.json
iolaus ledger   --run RUN [ID]
iolaus verdict  --run RUN
```

## Checks and verdict

| | Check | Recorded by |
|---|---|---|
| K1 | the model with every `FIX_*` off reaches a violation | `tlc --fixes off` |
| K2 | the same model (same hash, ignoring `FIX_*` values) with every `FIX_*` on: no violation, or a counterexample | `tlc --fixes on` |
| K3 | a kernel without the fix reproduces the original bug (a report with one of the case's bug titles) | `replay` |
| K4 | a kernel with the fix, replayed with a schedule derived from a K2 counterexample, passes every step and reports a problem | `schedule`, `replay` |

`incomplete` needs K4. It names the chain and whether K2 violated the same
property as K1 (the original defect remains) or another (the fix introduced a
new violation). `no_violation_found` needs K1, a clean K2 and K3, within the
config's bounds. Anything else is `undecided`, with what is missing.

Built trees and objects are cached under `$IOLAUS_CACHE` (default
`~/.cache/iolaus`). A tree is keyed by the source path and the sched patch,
and an object directory by the config fragments. Each build undoes the
previous build's patches and applies its own, so only the touched files are
recompiled.

## Schedule points

`iolaus_point("name")` in the kernel, or `iolaus_point("name")` from
`iolaus_user.h` in a trigger. While a schedule
`{"steps": [...], "timeout_ms": N}` is armed, a task reaching a point listed in
the remaining steps waits until all earlier steps have passed. It sleeps where
it can, and spins where it cannot (atomic context, softirq, any RCU read-side
critical section).
Points not listed pass immediately. A wait longer than `timeout_ms` abandons
the schedule. Every arrival and pass is logged with task, CPU and step, in
`/sys/kernel/debug/iolaus/events`.

## Tests

```
IOLAUS_REPORT_TOOL=.../kernel_report_tool IOLAUS_TLA2TOOLS=.../tla2tools.jar \
    python3 -m unittest discover -s tests -t .
tests/smoke/run.sh RUN_DIR LINUX_6.14_SRC IMAGE IMAGE_KEY REPORT_TOOL TLA2TOOLS
```
