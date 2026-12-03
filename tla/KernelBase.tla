---- MODULE KernelBase ----
(***************************************************************************)
(* Constants shared by the Iolaus kernel semantics modules. A model that    *)
(* EXTENDS several of them gets these declarations once.                    *)
(*                                                                          *)
(*   Threads  the tasks, workers and handlers of the model                 *)
(*   Objects  the kernel objects whose lifetime the model tracks           *)
(*                                                                          *)
(* Each module records the misuses it detects in its own set-valued ghost   *)
(* variable (allocBad, krefBad, lockBad, wqBad). A module's actions write   *)
(* only that module's variables, so actions of different modules can be    *)
(* conjoined in one step; call at most one action of a module per step.    *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS Threads, Objects

NoThread == "none"
====
