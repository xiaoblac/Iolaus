---- MODULE KrefLookup ----
(***************************************************************************)
(* Lookup litmus. obj sits in a table guarded by lock tbl; the table does  *)
(* not hold a reference. The owner drops the only reference, then removes  *)
(* obj from the table under tbl and frees it. A lookup takes tbl, finds    *)
(* obj and takes a reference, then uses obj and drops the reference.       *)
(*   TRYGET = TRUE   the lookup uses kref_get_unless_zero(): safe          *)
(*   TRYGET = FALSE  the lookup uses kref_get(): it can increment a zero   *)
(*                   count ("addition on 0") and then use the freed obj    *)
(***************************************************************************)
EXTENDS Alloc, Kref, Lock

CONSTANTS TRYGET

VARIABLES inTable, got, opc, lpc

vars == <<inTable, got, opc, lpc, allocVars, krefVars, lockVars>>

Init == /\ AllocInit({"obj"}) /\ KrefInit([o \in Objects |-> 1]) /\ LockInit
        /\ inTable = TRUE /\ got = FALSE /\ opc = "put" /\ lpc = "lock"

OPut == /\ opc = "put" /\ opc' = IF KrefPutReleases("obj") THEN "lock" ELSE "done"
        /\ KrefPut("obj") /\ UNCHANGED <<inTable, got, lpc, allocVars, lockVars>>
OLock == /\ opc = "lock" /\ opc' = "remove" /\ Acquire("owner", "tbl")
         /\ UNCHANGED <<inTable, got, lpc, allocVars, krefVars>>
ORemove == /\ opc = "remove" /\ opc' = "free" /\ inTable' = FALSE /\ Release("owner", "tbl")
           /\ UNCHANGED <<got, lpc, allocVars, krefVars>>
OFree == /\ opc = "free" /\ opc' = "done" /\ Free("obj")
         /\ UNCHANGED <<inTable, got, lpc, krefVars, lockVars>>

LLock == /\ lpc = "lock" /\ lpc' = "get" /\ Acquire("lookup", "tbl")
         /\ UNCHANGED <<inTable, got, opc, allocVars, krefVars>>
LGet == /\ lpc = "get" /\ lpc' = "unlock"
        /\ IF ~inTable THEN UNCHANGED <<got, krefVars>>
           ELSE IF TRYGET THEN got' = KrefTryGetOk("obj") /\ KrefTryGet("obj")
           ELSE got' = TRUE /\ KrefGet("obj")
        /\ UNCHANGED <<inTable, opc, allocVars, lockVars>>
LUnlock == /\ lpc = "unlock" /\ lpc' = IF got THEN "use" ELSE "done"
           /\ Release("lookup", "tbl")
           /\ UNCHANGED <<inTable, got, opc, allocVars, krefVars>>
LUse == /\ lpc = "use" /\ lpc' = "put" /\ Access({"obj"})
        /\ UNCHANGED <<inTable, got, opc, krefVars, lockVars>>
LPut == /\ lpc = "put" /\ lpc' = "done" /\ KrefPut("obj")
        /\ UNCHANGED <<inTable, got, opc, allocVars, lockVars>>

Finished == opc = "done" /\ lpc = "done" /\ UNCHANGED vars

Next == OPut \/ OLock \/ ORemove \/ OFree \/ LLock \/ LGet \/ LUnlock \/ LUse \/ LPut \/ Finished

Spec == Init /\ [][Next]_vars

Safe == NoAllocMisuse /\ NoKrefMisuse /\ NoLockMisuse
====
