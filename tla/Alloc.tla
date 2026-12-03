---- MODULE Alloc ----
(***************************************************************************)
(* Object lifetime: allocation, kfree(), and accesses.                      *)
(*                                                                          *)
(* An object is "unalloc", "live" or "freed". Access(S) is any read or      *)
(* write of the objects in S. The misuses recorded in allocBad are those   *)
(* KASAN reports (mm/kasan/report.c, v6.14):                                *)
(*   use-after-free   access to a freed object                             *)
(*   double-free      kfree() of a freed object                            *)
(*   invalid-free     kfree() of an object that was never allocated        *)
(* A freed object is never reallocated: the model does not reuse memory.   *)
(***************************************************************************)
EXTENDS KernelBase

VARIABLES allocState, allocBad

allocVars == <<allocState, allocBad>>

AllocInit(live) ==
    /\ allocState = [o \in Objects |-> IF o \in live THEN "live" ELSE "unalloc"]
    /\ allocBad = {}

Live(o) == allocState[o] = "live"
Freed(o) == allocState[o] = "freed"

Alloc(o) ==
    /\ allocState[o] = "unalloc"
    /\ allocState' = [allocState EXCEPT ![o] = "live"]
    /\ UNCHANGED allocBad

Free(o) ==
    /\ allocState' = [allocState EXCEPT ![o] = "freed"]
    /\ allocBad' = CASE allocState[o] = "live"  -> allocBad
                     [] allocState[o] = "freed" -> allocBad \cup {[kind |-> "double-free", obj |-> o]}
                     [] OTHER                   -> allocBad \cup {[kind |-> "invalid-free", obj |-> o]}

Access(S) ==
    /\ allocBad' = allocBad \cup {[kind |-> "use-after-free", obj |-> o] : o \in {x \in S : Freed(x)}}
    /\ UNCHANGED allocState

NoAllocMisuse == allocBad = {}
====
