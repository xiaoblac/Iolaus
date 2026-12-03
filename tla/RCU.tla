---- MODULE RCU ----
(***************************************************************************)
(* RCU read-side critical sections and grace periods (v6.14).               *)
(*                                                                          *)
(* Readers. kernel/rcu/tree.c (comment of synchronize_rcu): "RCU read-side *)
(* critical sections are delimited by rcu_read_lock() and                  *)
(* rcu_read_unlock(), and may be nested. In addition, but only in v5.0 and *)
(* later, regions of code across which interrupts, preemption, or softirqs *)
(* have been disabled also serve as RCU read-side critical sections. This  *)
(* includes hardware interrupt handlers, softirq handlers, and NMI         *)
(* handlers." So call RcuReadLock(t)/RcuReadUnlock(t) for every such       *)
(* region, not only for rcu_read_lock(): local_bh_disable(),               *)
(* spin_lock_bh(), preempt_disable(), local_irq_save(), spin_lock_irq*(),  *)
(* and for the whole of a softirq or hardirq handler.                      *)
(*                                                                          *)
(* Grace periods. A waiter u in RcuWaiters is one synchronize_rcu() call   *)
(* or one call_rcu() callback. RcuGpStart(u) records the tasks that are    *)
(* readers at that moment; each leaves the set when it exits its          *)
(* outermost read-side section. RcuGpDone(u) holds once the set is empty:  *)
(* synchronize_rcu() may return, or the callback may run. Readers that     *)
(* begin after RcuGpStart(u) do not delay u ("the caller might well be     *)
(* executing concurrently with new RCU read-side critical sections that    *)
(* began while synchronize_rcu() was waiting").                            *)
(*                                                                          *)
(*   synchronize_rcu():  RcuGpStart(u) in one step, then a step with       *)
(*                       RcuGpEnd(u) (enabled when done) to return.        *)
(*   call_rcu(cb):       RcuGpStart(cb); the callback is a later step     *)
(*                       conjoined with RcuGpEnd(cb).                      *)
(*                                                                          *)
(* The model does not cover memory ordering; it models RCU's guarantee as *)
(* stated above. A task that calls synchronize_rcu() inside its own reader *)
(* waits forever; TLC reports that as a deadlock if deadlock checking is   *)
(* on.                                                                     *)
(***************************************************************************)
EXTENDS KernelBase

CONSTANTS RcuWaiters

VARIABLES rcuNest, rcuWait, rcuGp

rcuVars == <<rcuNest, rcuWait, rcuGp>>

RcuInit ==
    /\ rcuNest = [t \in Threads |-> 0]
    /\ rcuWait = [u \in RcuWaiters |-> {}]
    /\ rcuGp = [u \in RcuWaiters |-> "idle"]

RcuReader(t) == rcuNest[t] > 0

RcuReadLock(t) ==
    /\ rcuNest' = [rcuNest EXCEPT ![t] = @ + 1]
    /\ UNCHANGED <<rcuWait, rcuGp>>

RcuReadUnlock(t) ==
    /\ rcuNest[t] > 0
    /\ rcuNest' = [rcuNest EXCEPT ![t] = @ - 1]
    /\ rcuWait' = IF rcuNest[t] = 1
                  THEN [u \in RcuWaiters |-> rcuWait[u] \ {t}]
                  ELSE rcuWait
    /\ UNCHANGED rcuGp

RcuGpStart(u) ==
    /\ rcuGp[u] = "idle"
    /\ rcuGp' = [rcuGp EXCEPT ![u] = "waiting"]
    /\ rcuWait' = [rcuWait EXCEPT ![u] = {t \in Threads : rcuNest[t] > 0}]
    /\ UNCHANGED rcuNest

RcuGpDone(u) == rcuGp[u] = "waiting" /\ rcuWait[u] = {}

RcuGpEnd(u) ==
    /\ RcuGpDone(u)
    /\ rcuGp' = [rcuGp EXCEPT ![u] = "idle"]
    /\ UNCHANGED <<rcuNest, rcuWait>>
====
