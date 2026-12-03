---- MODULE Kref ----
(***************************************************************************)
(* Reference counts: kref and refcount_t (include/linux/kref.h,            *)
(* lib/refcount.c, v6.14).                                                  *)
(*                                                                          *)
(*   KrefGet(o)       kref_get / refcount_inc                              *)
(*   KrefTryGet(o)    kref_get_unless_zero / refcount_inc_not_zero;        *)
(*                    succeeds iff KrefTryGetOk(o) held before the step    *)
(*   KrefPut(o)       kref_put / refcount_dec_and_test; the count reaches  *)
(*                    zero, and the release function must run, iff         *)
(*                    KrefPutReleases(o) held before the step. Conjoin     *)
(*                    the release (for example Free(o)) in the same step:  *)
(*                    kref_put() calls release() before returning.         *)
(*                                                                          *)
(* krefBad records what refcount_warn_saturate() reports:                  *)
(*   "addition on 0"  increment of a zero count (REFCOUNT_ADD_UAF)         *)
(*   "underflow"      decrement of a zero count (REFCOUNT_SUB_UAF)         *)
(* After either, the kernel saturates the count; the model leaves it at 0. *)
(***************************************************************************)
EXTENDS KernelBase

VARIABLES krefCount, krefBad

krefVars == <<krefCount, krefBad>>

KrefInit(init) ==
    /\ krefCount = init
    /\ krefBad = {}

KrefGet(o) ==
    /\ krefCount' = [krefCount EXCEPT ![o] = IF @ = 0 THEN 0 ELSE @ + 1]
    /\ krefBad' = IF krefCount[o] = 0
                  THEN krefBad \cup {[kind |-> "addition on 0", obj |-> o]}
                  ELSE krefBad

KrefTryGetOk(o) == krefCount[o] > 0

KrefTryGet(o) ==
    /\ krefCount' = [krefCount EXCEPT ![o] = IF @ = 0 THEN 0 ELSE @ + 1]
    /\ UNCHANGED krefBad

KrefPutReleases(o) == krefCount[o] = 1

KrefPut(o) ==
    /\ krefCount' = [krefCount EXCEPT ![o] = IF @ = 0 THEN 0 ELSE @ - 1]
    /\ krefBad' = IF krefCount[o] = 0
                  THEN krefBad \cup {[kind |-> "underflow", obj |-> o]}
                  ELSE krefBad

NoKrefMisuse == krefBad = {}
====
