---- MODULE RcuFree ----
(***************************************************************************)
(* Grace-period litmus. A reader loads a published pointer and uses the     *)
(* object; the updater unpublishes it, waits for a grace period            *)
(* (synchronize_rcu) and frees it.                                          *)
(*   SYNC = FALSE         the updater frees without waiting                 *)
(*   MARK_READER = FALSE  the reader's region (for example spin_lock_bh     *)
(*                        without rcu_read_lock) is not marked as a reader; *)
(*                        since v5.0 the kernel does treat it as one, so    *)
(*                        such a model reports a use-after-free the kernel *)
(*                        cannot have.                                     *)
(***************************************************************************)
EXTENDS Alloc, RCU

CONSTANTS SYNC, MARK_READER

VARIABLES ptr, snap, rpc, upc

vars == <<ptr, snap, rpc, upc, allocVars, rcuVars>>

Init == /\ AllocInit({"obj"}) /\ RcuInit
        /\ ptr = "obj" /\ snap = "none" /\ rpc = "lock" /\ upc = "unpublish"

RLock == /\ rpc = "lock" /\ rpc' = "load"
         /\ IF MARK_READER THEN RcuReadLock("reader") ELSE UNCHANGED rcuVars
         /\ UNCHANGED <<ptr, snap, upc, allocVars>>
RLoad == /\ rpc = "load" /\ rpc' = "use" /\ snap' = ptr
         /\ UNCHANGED <<ptr, upc, allocVars, rcuVars>>
RUse == /\ rpc = "use" /\ rpc' = "unlock"
        /\ Access(IF snap = "none" THEN {} ELSE {snap})
        /\ UNCHANGED <<ptr, snap, upc, rcuVars>>
RUnlock == /\ rpc = "unlock" /\ rpc' = "done"
           /\ IF MARK_READER THEN RcuReadUnlock("reader") ELSE UNCHANGED rcuVars
           /\ UNCHANGED <<ptr, snap, upc, allocVars>>

UUnpublish == /\ upc = "unpublish" /\ ptr' = "none"
              /\ upc' = IF SYNC THEN "gpstart" ELSE "free"
              /\ UNCHANGED <<snap, rpc, allocVars, rcuVars>>
UGpStart == /\ upc = "gpstart" /\ upc' = "gpend" /\ RcuGpStart("sync")
            /\ UNCHANGED <<ptr, snap, rpc, allocVars>>
UGpEnd == /\ upc = "gpend" /\ upc' = "free" /\ RcuGpEnd("sync")
          /\ UNCHANGED <<ptr, snap, rpc, allocVars>>
UFree == /\ upc = "free" /\ upc' = "done" /\ Free("obj")
         /\ UNCHANGED <<ptr, snap, rpc, rcuVars>>

Finished == rpc = "done" /\ upc = "done" /\ UNCHANGED vars

Next == RLock \/ RLoad \/ RUse \/ RUnlock \/ UUnpublish \/ UGpStart \/ UGpEnd \/ UFree \/ Finished

Spec == Init /\ [][Next]_vars
====
