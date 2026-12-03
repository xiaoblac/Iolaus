---- MODULE Workqueue ----
(***************************************************************************)
(* Work items (kernel/workqueue.c, v6.14).                                  *)
(*                                                                          *)
(*   QueueWork(w)      queue_work(). It queues w and returns true iff       *)
(*                     QueueWorkOk(w) held before the step: queue_work_on() *)
(*                     does test_and_set_bit(WORK_STRUCT_PENDING_BIT) and   *)
(*                     fails if w is already pending or disabled.           *)
(*   WorkStart(w)      a worker picks w up. process_one_work() clears       *)
(*                     PENDING (set_work_pool_and_clear_pending) before it  *)
(*                     calls the work function, so w can be queued again    *)
(*                     while it runs. A work item never runs concurrently  *)
(*                     with itself ("to guarantee non-reentrancy"), so      *)
(*                     WorkStart(w) waits until w is not running.          *)
(*   WorkFinish(w)     the work function returned.                          *)
(*   The work function's own steps go between WorkStart and WorkFinish;    *)
(*   guard them with WorkRunning(w).                                        *)
(*   CancelWorkSyncBegin(w), then CancelWorkSyncEnd(w):                    *)
(*                     cancel_work_sync(). __cancel_work_sync() removes w   *)
(*                     from the queue and disables it (WORK_CANCEL_DISABLE),*)
(*                     so queue_work() fails meanwhile, waits for a running *)
(*                     instance (__flush_work), then enables w again. It    *)
(*                     returns true iff CancelWasPending(w) held at Begin.  *)
(*   FlushWorkDone(w)  flush_work() may return. The kernel waits for "the   *)
(*                     last queueing instance": w "is guaranteed to be idle *)
(*                     on return if it hasn't been requeued since flush     *)
(*                     started". The model waits until w is neither pending *)
(*                     nor running, which is stronger when w is requeued    *)
(*                     during the flush: then the model sees fewer          *)
(*                     behaviors than the kernel.                           *)
(*   RetireWork(w)     the memory holding w is freed. Freeing w while it is *)
(*                     pending is what debugobjects reports as "free active *)
(*                     object" (work_struct): w is activated when queued   *)
(*                     and deactivated when a worker starts it              *)
(*                     (debug_work_deactivate in process_one_work). Queueing *)
(*                     or starting a retired w touches freed memory.        *)
(*                                                                          *)
(* wqBad records "free active work", "queue freed work", "run freed work".  *)
(***************************************************************************)
EXTENDS KernelBase

CONSTANTS Works

VARIABLES wqPending, wqRunning, wqDisabled, wqRetired, wqBad

wqVars == <<wqPending, wqRunning, wqDisabled, wqRetired, wqBad>>

WqInit ==
    /\ wqPending = [w \in Works |-> FALSE]
    /\ wqRunning = [w \in Works |-> FALSE]
    /\ wqDisabled = [w \in Works |-> FALSE]
    /\ wqRetired = [w \in Works |-> FALSE]
    /\ wqBad = {}

WorkPending(w) == wqPending[w]
WorkRunning(w) == wqRunning[w]
WorkIdle(w) == ~wqPending[w] /\ ~wqRunning[w]

QueueWorkOk(w) == ~wqPending[w] /\ ~wqDisabled[w]

QueueWork(w) ==
    /\ wqPending' = [wqPending EXCEPT ![w] = @ \/ ~wqDisabled[w]]
    /\ wqBad' = IF wqRetired[w]
                THEN wqBad \cup {[kind |-> "queue freed work", obj |-> w]}
                ELSE wqBad
    /\ UNCHANGED <<wqRunning, wqDisabled, wqRetired>>

WorkStart(w) ==
    /\ wqPending[w]
    /\ ~wqRunning[w]
    /\ wqPending' = [wqPending EXCEPT ![w] = FALSE]
    /\ wqRunning' = [wqRunning EXCEPT ![w] = TRUE]
    /\ wqBad' = IF wqRetired[w]
                THEN wqBad \cup {[kind |-> "run freed work", obj |-> w]}
                ELSE wqBad
    /\ UNCHANGED <<wqDisabled, wqRetired>>

WorkFinish(w) ==
    /\ wqRunning[w]
    /\ wqRunning' = [wqRunning EXCEPT ![w] = FALSE]
    /\ UNCHANGED <<wqPending, wqDisabled, wqRetired, wqBad>>

CancelWasPending(w) == wqPending[w]

CancelWorkSyncBegin(w) ==
    /\ wqPending' = [wqPending EXCEPT ![w] = FALSE]
    /\ wqDisabled' = [wqDisabled EXCEPT ![w] = TRUE]
    /\ UNCHANGED <<wqRunning, wqRetired, wqBad>>

CancelWorkSyncEnd(w) ==
    /\ wqDisabled[w]
    /\ ~wqRunning[w]
    /\ wqDisabled' = [wqDisabled EXCEPT ![w] = FALSE]
    /\ UNCHANGED <<wqPending, wqRunning, wqRetired, wqBad>>

FlushWorkDone(w) == WorkIdle(w)

RetireWork(w) ==
    /\ wqRetired' = [wqRetired EXCEPT ![w] = TRUE]
    /\ wqBad' = IF wqPending[w]
                THEN wqBad \cup {[kind |-> "free active work", obj |-> w]}
                ELSE wqBad
    /\ UNCHANGED <<wqPending, wqRunning, wqDisabled>>

NoWorkMisuse == wqBad = {}
====
