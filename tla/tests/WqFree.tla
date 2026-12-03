---- MODULE WqFree ----
(***************************************************************************)
(* Work-item litmus. The owner queues the work embedded in obj twice, then *)
(* frees obj; a worker runs the work, whose function uses obj.              *)
(* The second queue_work() fails while the first is pending, so the work   *)
(* runs at most as often as queue_work() succeeded (RunsBounded).           *)
(*   CANCEL = TRUE   cancel_work_sync() before kfree(): safe               *)
(*   CANCEL = FALSE  kfree() with the work pending or running              *)
(***************************************************************************)
EXTENDS Alloc, Workqueue

CONSTANTS CANCEL

VARIABLES opc, wpc, queued, runs

vars == <<opc, wpc, queued, runs, allocVars, wqVars>>

Init == /\ AllocInit({"obj"}) /\ WqInit
        /\ opc = "q1" /\ wpc = "idle" /\ queued = 0 /\ runs = 0

OQueue(next) == /\ queued' = IF QueueWorkOk("w") THEN queued + 1 ELSE queued
                /\ QueueWork("w") /\ opc' = next
                /\ UNCHANGED <<wpc, runs, allocVars>>
OQ1 == opc = "q1" /\ OQueue("q2")
OQ2 == opc = "q2" /\ OQueue(IF CANCEL THEN "cancel" ELSE "free")
OCancel == /\ opc = "cancel" /\ opc' = "cancelwait" /\ CancelWorkSyncBegin("w")
           /\ UNCHANGED <<wpc, queued, runs, allocVars>>
OCancelWait == /\ opc = "cancelwait" /\ opc' = "free" /\ CancelWorkSyncEnd("w")
               /\ UNCHANGED <<wpc, queued, runs, allocVars>>
OFree == /\ opc = "free" /\ opc' = "done"
         /\ Free("obj") /\ RetireWork("w")
         /\ UNCHANGED <<wpc, queued, runs>>

WStart == /\ wpc = "idle" /\ wpc' = "body" /\ WorkStart("w") /\ runs' = runs + 1
          /\ UNCHANGED <<opc, queued, allocVars>>
WBody == /\ wpc = "body" /\ wpc' = "finish" /\ Access({"obj"})
         /\ UNCHANGED <<opc, queued, runs, wqVars>>
WFinish == /\ wpc = "finish" /\ wpc' = "idle" /\ WorkFinish("w")
           /\ UNCHANGED <<opc, queued, runs, allocVars>>

Finished == opc = "done" /\ wpc = "idle" /\ ~WorkPending("w") /\ UNCHANGED vars

Next == OQ1 \/ OQ2 \/ OCancel \/ OCancelWait \/ OFree \/ WStart \/ WBody \/ WFinish \/ Finished

Spec == Init /\ [][Next]_vars

RunsBounded == runs <= queued
Safe == NoAllocMisuse /\ NoWorkMisuse /\ RunsBounded
====
