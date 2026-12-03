---- MODULE LockCounter ----
(***************************************************************************)
(* Mutual-exclusion litmus: two tasks do x := x + 1 as a read and a write. *)
(*   LOCKED = TRUE   inside spin_lock(l): no update is lost                *)
(*   LOCKED = FALSE  without the lock: an update can be lost               *)
(***************************************************************************)
EXTENDS Lock

CONSTANTS LOCKED

VARIABLES x, pc, tmp

vars == <<x, pc, tmp, lockVars>>

Init == /\ LockInit /\ x = 0
        /\ pc = [t \in Threads |-> "lock"] /\ tmp = [t \in Threads |-> 0]

Step(t, from, to) == pc[t] = from /\ pc' = [pc EXCEPT ![t] = to]

TLock(t) == /\ Step(t, "lock", "read")
            /\ IF LOCKED THEN Acquire(t, "l") ELSE UNCHANGED lockVars
            /\ UNCHANGED <<x, tmp>>
TRead(t) == /\ Step(t, "read", "write") /\ tmp' = [tmp EXCEPT ![t] = x]
            /\ UNCHANGED <<x, lockVars>>
TWrite(t) == /\ Step(t, "write", "unlock") /\ x' = tmp[t] + 1
             /\ UNCHANGED <<tmp, lockVars>>
TUnlock(t) == /\ Step(t, "unlock", "done")
              /\ IF LOCKED THEN Release(t, "l") ELSE UNCHANGED lockVars
              /\ UNCHANGED <<x, tmp>>

AllDone == \A t \in Threads : pc[t] = "done"
Finished == AllDone /\ UNCHANGED vars

Next == (\E t \in Threads : TLock(t) \/ TRead(t) \/ TWrite(t) \/ TUnlock(t)) \/ Finished

Spec == Init /\ [][Next]_vars

NoLostUpdate == AllDone => x = Cardinality(Threads)
Safe == NoLostUpdate /\ NoLockMisuse
====
