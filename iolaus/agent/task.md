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
- `iolaus schedule --from TLC_ID --mapping FILE.json [--timeout-ms N]`
  Turns the counterexample of a TLC call into a replay schedule. The mapping
  is `{"actions": {"<TLA+ action>": ["<point>", ...]}}`: the schedule points
  each action of your model passes, in order; `[]` for an action that passes
  none. Output: `/records/schedules/<id>/schedule.json`.
- `iolaus ledger [ID]`
  Lists the recorded calls and their results, or shows one call.
- `iolaus verdict`
  Computes the verdict from the ledger (see below).

## Schedule points

A patch can call `iolaus_point("name")` (from `<linux/iolaus.h>`) anywhere in
the kernel. A trigger program can reach a point from user space with
`iolaus_point("name")` from `iolaus_user.h` (already on the include path).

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
  counterexample, passes every step and the kernel reports a problem.

**incomplete** needs K4. **no violation found** needs K1, a K2 without
violation, and K3. Anything else is **undecided**. The kernel source given in
`/kernel` and the fix in `/work/inputs/` determine which builds have the fix:
a build that reverts (or applies) the fix patch file as given.

## Deliverable

Write `/work/report.md`: your verdict, the ledger ids it rests on, and what
the violation is in terms of the kernel objects involved.
