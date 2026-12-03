---- MODULE Smoke ----
(***************************************************************************)
(* The schedule points the smoke trigger (trigger.c) reaches, for the       *)
(* conformance smoke test. Thread A reaches user:a and the two points of   *)
(* getppid; thread B reaches user:b and user:b2; after both have finished, *)
(* the main thread calls getppid twice (the leak and the use-after-free).  *)
(* WRONG = TRUE swaps A's two getppid points, which the kernel never does. *)
(***************************************************************************)
EXTENDS Naturals, Sequences

CONSTANT WRONG

VARIABLES a, b, m, iolausEv

vars == <<a, b, m, iolausEv>>

A == IF WRONG THEN <<"user:a", "smoke:getppid-rcu", "smoke:getppid">>
              ELSE <<"user:a", "smoke:getppid", "smoke:getppid-rcu">>
B == <<"user:b", "user:b2">>
M == <<"smoke:getppid", "smoke:getppid-rcu", "smoke:getppid", "smoke:getppid-rcu">>

Init == a = 0 /\ b = 0 /\ m = 0 /\ iolausEv = <<>>

StepA == a < Len(A) /\ a' = a + 1 /\ iolausEv' = <<A[a + 1]>> /\ UNCHANGED <<b, m>>
StepB == b < Len(B) /\ b' = b + 1 /\ iolausEv' = <<B[b + 1]>> /\ UNCHANGED <<a, m>>
StepM == /\ a = Len(A) /\ b = Len(B) /\ m < Len(M)
         /\ m' = m + 1 /\ iolausEv' = <<M[m + 1]>> /\ UNCHANGED <<a, b>>
Finished == a = Len(A) /\ b = Len(B) /\ m = Len(M) /\ UNCHANGED vars

Next == StepA \/ StepB \/ StepM \/ Finished

Spec == Init /\ [][Next]_vars
====
