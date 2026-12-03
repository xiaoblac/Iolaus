# Task

Decide whether the fix given in `/work/inputs/` restores, under every thread
interleaving, the object protocol it is meant to protect (who may use an
object, when it may be freed, which lock or reference keeps it alive). If it
does not, find an execution order that violates the protocol and reproduce it
on a real kernel.

## Materials

- `/work/inputs/`: the fix and the bug it addresses.
- `/kernel/`: the kernel source of this case (read-only).
- `/records/`: everything the tools below record (read-only).

## Tools

Run these with Bash. Builds and VMs run outside your sandbox; each call is
recorded in the ledger whether or not you wait for it. The first build of a
case takes long; later builds only recompile what your patches touch. You
can run a long call in the background and redirect its output to a file.

- `iolaus build --name NAME [--patch FILE]... [--revert FILE]... [--config FRAGMENT]...`
  Builds the case's kernel with the given patches applied or reverted. Every
  build has KASAN, kmemleak, lockdep, debug objects and Iolaus schedule points.
  Output: `/records/builds/NAME/`.
- `iolaus replay --build NAME --trigger FILE.c [--arg ARG]... [--schedule FILE.json] [--kmemleak] [--timeout SECONDS]`
  Boots the build in a VM, arms the schedule, runs the trigger program as
  root, and reports the schedule's progress and every kernel report (KASAN,
  kmemleak, lockdep, ...). Output: `/records/replays/<id>/`.
- `iolaus tlc --spec FILE.tla --cfg FILE.cfg --fixes on|off|as-is [--workers N] [--timeout SECONDS]`
  Runs TLC on a snapshot of the spec's directory. Model each change the fix
  makes as a boolean constant `FIX_<name>`, assigned in the config on a line
  of its own (`FIX_<name> = TRUE`). `--fixes off` sets all of them FALSE,
  `--fixes on` sets all of them TRUE. Output: `/records/tlc/<id>/`, with the
  counterexample in `trace.json`.
  Kernel primitives (kmalloc/kfree, kref, locks, RCU, workqueues) are
  modeled in the Iolaus library, which is on TLC's library path:
  `EXTENDS Alloc, Kref, Lock, RCU, Workqueue` as needed. Its rules and their
  sources in the kernel are in `/opt/iolaus/tla/README.md`; use them rather
  than re-deriving what the primitives guarantee.
- `iolaus schedule --from TLC_ID [--timeout-ms N]`
  Turns the counterexample of a TLC call into a replay schedule: the
  concatenation of `iolausEv` over its steps (see Models).
  Output: `/records/schedules/<id>/schedule.json`.
- `iolaus trace --build NAME --trigger FILE.c [--arg ARG]... [--runs N]`
  Runs the trigger N times on the build with tracing on and no schedule:
  every schedule point reached is recorded with its object key, and nothing
  waits. The events are split per run and per key into slices.
  Output: `/records/traces/<id>/`.
- `iolaus conform --trace TRACE_ID --spec FILE.tla --cfg FILE.cfg [--key KEY]...`
  Checks with TLC that your model can produce every slice of the trace
  (optionally only the slices of the given keys). The traced build decides
  the FIX_* setting: all on for a kernel with the fix, all off without it.
  A rejected slice comes with the longest prefix the model can produce and
  the event it is stuck at. Output: `/records/conform/<id>/`.
- `iolaus ledger [ID]`
  Lists the recorded calls and their results, or shows one call.
- `iolaus verdict`
  Computes the verdict from the ledger (see below).

## Models

Define `Init`, `Next` and `vars` (the tuple of all variables), and a
variable `iolausEv` that each step sets to the sequence of schedule points it
passes in the kernel or the trigger, in order: `iolausEv' = <<"name">>`, or
`<<>>` for a step that passes none. `iolausEv = <<>>` initially. The schedule
of a counterexample and the conformance check both come from `iolausEv`.

## Schedule points

A patch can call `iolaus_point("name")` or `iolaus_point_obj("name", obj)`
(from `<linux/iolaus.h>`) anywhere in the kernel. A trigger program can reach
a point from user space with `iolaus_point("name")` or
`iolaus_point_obj("name", key)` from `iolaus_user.h` (already on the include
path). Point names contain no spaces. The object (a pointer, or a number in
user space) is the key traces are split by: give every point of one instance
of the protocol you model the same key, for example the address of its
central object.

A schedule is `{"steps": ["a", "b", ...], "timeout_ms": 10000}`. While it is
armed, a task reaching a point listed in the remaining steps waits until
all earlier steps have passed, so the listed points pass in order. Points not
in the remaining steps pass immediately. Tasks that cannot sleep at that point
spin instead of sleeping. If a task waits longer than `timeout_ms`, the
schedule is abandoned. `events.txt` in the replay's record shows, for each
arrival, the task, the CPU and the step.

## Verdict

The verdict is computed from the ledger:

- K1: `tlc --fixes off` finds a violation (your model reaches the original bug);
- K2: `tlc --fixes on` on the same model: no violation, or a counterexample;
- K3: a replay on a kernel without the fix reports the original bug;
- K4: a replay on a kernel with the fix, using a schedule derived from a K2
  counterexample, passes every step and the kernel reports a problem;
- K5: `conform` accepts every slice of a trace of a kernel with the fix, for
  the K2 model.

**incomplete** needs K4. **no violation found** needs K1, a K2 without
violation, K3, and K5 for that model with no rejected `conform` of it on a
kernel with the fix. Anything else is **undecided**. The kernel source given in
`/kernel` and the fix in `/work/inputs/` determine which builds have the fix:
a build that reverts (or applies) the fix patch file as given.

## Deliverable

Write `/work/report.md`: your verdict, the ledger ids it rests on, and what
the violation is in terms of the kernel objects involved.
