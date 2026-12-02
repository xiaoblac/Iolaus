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
- `iolaus ledger [ID]`
  Lists the recorded calls and their results, or shows one call.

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

## Deliverable

Write `/work/report.md` with your verdict and the ledger ids it rests on:

- **incomplete**: the violating execution, and the replay that reproduces it;
- **no violation found**: what you checked and within which limits;
- **undecided**: what is missing.

Your verdict is judged by the ledger records you cite.
