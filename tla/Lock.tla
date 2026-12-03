---- MODULE Lock ----
(***************************************************************************)
(* Mutual exclusion: spinlocks and mutexes (owner only, no queueing order). *)
(*                                                                          *)
(*   Acquire(t, l)  enabled only while l is free. A task acquiring a lock  *)
(*                  it already holds never proceeds; TLC reports that as   *)
(*                  a deadlock if deadlock checking is on.                 *)
(*   Release(t, l)  lockBad records a release by a task that does not      *)
(*                  hold l (lockdep: "bad unlock balance detected").       *)
(*                                                                          *)
(* spin_lock_bh(), spin_lock_irq() and spin_lock_irqsave() also disable    *)
(* softirqs or interrupts, which makes the critical section an RCU reader  *)
(* (see RCU.tla): conjoin RcuReadLock/RcuReadUnlock with Acquire/Release.  *)
(***************************************************************************)
EXTENDS KernelBase

CONSTANTS Locks

VARIABLES lockOwner, lockBad

lockVars == <<lockOwner, lockBad>>

LockInit ==
    /\ lockOwner = [l \in Locks |-> NoThread]
    /\ lockBad = {}

Holds(t, l) == lockOwner[l] = t

Acquire(t, l) ==
    /\ lockOwner[l] = NoThread
    /\ lockOwner' = [lockOwner EXCEPT ![l] = t]
    /\ UNCHANGED lockBad

Release(t, l) ==
    /\ lockOwner' = [lockOwner EXCEPT ![l] = NoThread]
    /\ lockBad' = IF lockOwner[l] = t
                  THEN lockBad
                  ELSE lockBad \cup {[kind |-> "bad unlock", obj |-> l, thread |-> t]}

NoLockMisuse == lockBad = {}
====
