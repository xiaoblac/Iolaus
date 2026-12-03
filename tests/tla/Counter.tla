---- MODULE Counter ----
\* Two tasks increment x by reading it and writing it back. FIX_LOCK makes the
\* read-modify-write a critical section; without it an update can be lost.
\* iolausEv: the schedule points each step passes ("read", "write").
EXTENDS Naturals
CONSTANTS FIX_LOCK
VARIABLES x, pc, tmp, lock, iolausEv
vars == <<x, pc, tmp, lock, iolausEv>>
Procs == {1, 2}

Init == /\ x = 0
        /\ pc = [p \in Procs |-> "read"]
        /\ tmp = [p \in Procs |-> 0]
        /\ lock = 0
        /\ iolausEv = <<>>

Read(p) == /\ pc[p] = "read"
           /\ FIX_LOCK => lock = 0
           /\ lock' = IF FIX_LOCK THEN p ELSE lock
           /\ tmp' = [tmp EXCEPT ![p] = x]
           /\ pc' = [pc EXCEPT ![p] = "write"]
           /\ iolausEv' = <<"read">>
           /\ UNCHANGED x

Write(p) == /\ pc[p] = "write"
            /\ x' = tmp[p] + 1
            /\ lock' = IF FIX_LOCK THEN 0 ELSE lock
            /\ pc' = [pc EXCEPT ![p] = "done"]
            /\ iolausEv' = <<"write">>
            /\ UNCHANGED tmp

Done == \A p \in Procs : pc[p] = "done"

Next == \/ \E p \in Procs : Read(p) \/ Write(p)
        \/ Done /\ UNCHANGED vars

Spec == Init /\ [][Next]_vars

NoLostUpdate == Done => x = 2
====
