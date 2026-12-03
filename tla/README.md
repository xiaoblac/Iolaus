# Kernel semantics library

TLA+ modules for the kernel primitives that lifetime and locking fixes
depend on. A model uses them instead of re-deriving what the primitives
guarantee. Every rule below cites the v6.14 source it comes from; where a
module is coarser than the kernel, the difference is stated.

TLC has this directory on its library path (`iolaus tlc` sets
`-DTLA-Library`), so a model writes `EXTENDS Alloc, Kref, RCU, ...`.

## Using the modules

- `EXTENDS` the modules you need. They share `KernelBase`, which declares the
  constants `Threads` and `Objects` once. Set them in the config, together
  with each module's own constant (`Locks`, `Works`, `RcuWaiters`).
- Conjoin each module's initial predicate in `Init`: `AllocInit(live)`,
  `KrefInit(counts)`, `LockInit`, `WqInit`, `RcuInit`.
- Add each module's variable tuple to your `vars`, and list it in `UNCHANGED`
  when a step does not use the module: `allocVars`, `krefVars`, `lockVars`,
  `wqVars`, `rcuVars`.
- A step may conjoin actions of several modules. Use at most one action of
  each module per step, because each module writes its own variables.
- Each module records misuse in a ghost set, and `No<Module>Misuse` states
  that the set is empty. Check these as invariants next to your own.

## Primitives

| Kernel | Module operator | Source (v6.14) |
|---|---|---|
| `kmalloc` / `kfree` | `Alloc(o)`, `Free(o)` | |
| any access to an object | `Access(S)`: records `use-after-free` for freed objects in S | KASAN, `mm/kasan/report.c` |
| `kfree` of a freed object | `Free(o)` records `double-free` | KASAN |
| `kref_get`, `refcount_inc` | `KrefGet(o)`: records `addition on 0` on a zero count | `lib/refcount.c` `REFCOUNT_ADD_UAF` |
| `kref_get_unless_zero`, `refcount_inc_not_zero` | `KrefTryGet(o)`; succeeds iff `KrefTryGetOk(o)` | `include/linux/kref.h:129` |
| `kref_put`, `refcount_dec_and_test` | `KrefPut(o)`; release iff `KrefPutReleases(o)`, in the same step | `include/linux/kref.h:62`, `REFCOUNT_SUB_UAF` (`underflow`) |
| `spin_lock`, `mutex_lock` | `Acquire(t, l)`, `Release(t, l)`; release by a non-owner records `bad unlock` | lockdep |
| `spin_lock_bh`, `spin_lock_irq*` | `Acquire` + `RcuReadLock` (and `Release` + `RcuReadUnlock`) | see RCU |
| `rcu_read_lock` / `rcu_read_unlock` | `RcuReadLock(t)`, `RcuReadUnlock(t)` | |
| `local_bh_disable`, `preempt_disable`, `local_irq_save`, a softirq or hardirq handler | also `RcuReadLock(t)` ... `RcuReadUnlock(t)` | `kernel/rcu/tree.c:3242-3247`: since v5.0 these regions "also serve as RCU read-side critical sections" |
| `synchronize_rcu` | `RcuGpStart(u)`, then `RcuGpEnd(u)` (enabled when `RcuGpDone(u)`) | `kernel/rcu/tree.c:3233-3240` |
| `call_rcu(cb)` | `RcuGpStart(cb)`; the callback is a later step with `RcuGpEnd(cb)` | |
| `queue_work` | `QueueWork(w)`; returns true iff `QueueWorkOk(w)` (not pending, not disabled) | `kernel/workqueue.c:2390-2393` |
| a worker runs `w` | `WorkStart(w)` ... `WorkFinish(w)`; PENDING is cleared at start, so `w` can be requeued while it runs; never concurrent with itself | `kernel/workqueue.c:3204`, `:2275-2277` |
| `cancel_work_sync` | `CancelWorkSyncBegin(w)`, `CancelWorkSyncEnd(w)`; queueing fails in between; returns `CancelWasPending(w)` | `kernel/workqueue.c:4348-4370` |
| `flush_work` | wait for `FlushWorkDone(w)` | `kernel/workqueue.c:4252-4262` |
| freeing the memory that holds `w` | `RetireWork(w)`: records `free active work` if pending; queueing or running it later records `queue freed work` / `run freed work` | debugobjects (`lib/debugobjects.c`), `debug_work_deactivate` in `process_one_work` |

## Where the modules are coarser than the kernel

- `Alloc` never reuses freed memory, so it cannot express a freed object being
  reallocated as a different object.
- `Kref` leaves a count at 0 after `addition on 0` or `underflow`. The kernel
  saturates the count instead. Either way the misuse is recorded.
- `Lock` has no wait queue order and does not distinguish spinlocks from
  mutexes. Sleeping while holding a spinlock is not checked.
- `RCU` models the grace-period guarantee, not memory ordering. A task that
  starts a grace period inside its own reader waits forever, which TLC reports
  as a deadlock when deadlock checking is on.
- `FlushWorkDone(w)` waits until `w` is neither pending nor running. The
  kernel waits only for the instance queued before the flush ("guaranteed to
  be idle on return if it hasn't been requeued since flush started"). When `w`
  is requeued during a flush, the model therefore sees fewer behaviors than
  the kernel.
- Delayed work, `disable_work`/`enable_work`, and the `_bh` workqueues are not
  modeled.

## Self-checks

`tla/tests/` holds litmus models. Each config's first line states the
expected outcome, and `tests/test_tla_library.py` checks every one with TLC:

| Model | Correct use (no violation) | Misuse (violation) |
|---|---|---|
| `RcuFree` | updater waits for a grace period before `kfree` | no `synchronize_rcu`; or a BH-disabled reader not marked as a reader |
| `WqFree` | `cancel_work_sync` before `kfree`; a second `queue_work` while pending does not run the work again | `kfree` while the work is pending (`free active work`) |
| `KrefLookup` | lookup under the table lock uses `kref_get_unless_zero` | lookup uses `kref_get` after the last put (`addition on 0`) |
| `LockCounter` | read-modify-write under a lock | without the lock, an update is lost |
