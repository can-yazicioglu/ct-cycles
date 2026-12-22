# What the cores promise about timing

## In their own words

| Core | Promise | Where |
|---|---|---|
| Ibex with `SecureIbex` | With `data_ind_timing` set, execution times of all instructions are independent of input data. Branches execute the same way taken or not, and multiplication and division no longer finish early. | `doc/03_reference/security.rst` |
| CV32E40S | With `dataindtiming` set, division, remainder and branches have a fixed latency. | `docs/user_manual/source/xsecure.rst` |
| CV32E40S | Zkt, always. | `docs/user_manual/source/intro.rst` |
| Hazard3 | Zkt if it has no M extension, or if `MUL_FAST` and `MULH_FAST` are both set. Otherwise all of Zkt except `mulh` and `mulhsu`. | `doc/sections/introduction.adoc` |

Zkt is a part of the RISC-V scalar cryptography extensions. It lists instructions whose time must not depend on their data. For RV32 with M and C these are the arithmetic and logic instructions and the four multiplications. Loads, stores and conditional branches are excluded, and division is not on the list.

**What the manuals leave open, and say so**
- Ibex: accesses to addresses that are not aligned, the instruction cache, fetching from a slow memory, and the optional branch predictor.
- CV32E40S: accesses to addresses that are not aligned, stores to bufferable memory with wait states, and one more cycle for a branch or jump to a wide instruction that is not aligned.

Neither manual says anything about the instructions that a branch skips. The manual of Ibex says that an instruction across two words takes two fetches (`instruction_fetch.rst`). It names the cycle that this costs behind a branch for the optional branch predictor only.

## What was measured

50 instructions on 300 pairs of operands each: all pairs of 14 structured values and 104 random pairs from a fixed seed. The next instruction always uses the result. The table shows the least and the most cycles for the instructions with more than one count, at start address 0 modulo 4. The call and the return are included.

| Core | Instructions with more than one count |
| --- | --- |
| Ibex `small` | `div` `divu` `rem` `remu` 9 to 44, branches 8 to 10 |
| Ibex `opentitan`, mode off | `div` `divu` `rem` `remu` 8 to 43, branches 7 to 8 |
| Ibex `opentitan`, mode on | none |
| CV32E40S, mode off | `div` `divu` `rem` `remu` 9 to 41, branches 8 to 9 |
| CV32E40S, mode on | none |
| Hazard3 with a fast multiplier | `div` `rem` 25 to 26, branches 7 to 8 |
| Hazard3 without one | `mulh` `mulhsu` 40 to 43, `div` `rem` 41 to 42, branches 7 to 8 |

- With the mode on, each of the 50 instructions has one count on Ibex `opentitan` and on CV32E40S.
- Every instruction of the Zkt list has one count on every core, except `mulh` and `mulhsu` on Hazard3 without its fast multiplier, as its manual says.
- 300 pairs are a sample. For one circuit there is a proof, see below.

The branches in this test lead to the next instruction. Nothing is skipped, and both directions go on with the same code.

## Controls

Small programs whose answer follows from the rule. Each cell shows the cycles of the two paths, mode off and then mode on.

| Control | Ibex `small` | Ibex `opentitan` | CV32E40S | CV32E40S without PC hardening |
| --- | --- | --- | --- | --- |
| branch to the next instruction | 8 and 10 | 7 and 8, then 9 and 9 | 8 and 9, then 9 and 9 | 7 and 9, then 9 and 9 |
| two arms with the same work | 11 and 13 | 10 and 11, then 12 and 12 | 11 and 12, then 12 and 12 | 10 and 12, then 12 and 12 |
| padded for one cycle more | 11 and 12 | 10 and 10, then 12 and 11 | 11 and 11, then 12 and 11 | 10 and 11, then 12 and 11 |
| padded for two cycles more | 11 and 11 | 10 and 9, then 12 and 10 | 11 and 10, then 12 and 10 | 10 and 10, then 12 and 10 |
| padded with a branch that is always taken | 11 and 11 | 9 and 9, then 12 and 10 | 11 and 10, then 12 and 10 | 10 and 10, then 12 and 10 |

The first two rows show the mode at work: a branch with nothing to skip, and two arms that do the same work. The other three are padded so that the arms make up for a taken branch that costs more. Each of them is balanced on some core with the mode off, and none is with the mode on. The last row pads one arm with a branch that is always taken, as the example `branch-padding` of [Chroniton](https://github.com/anishathalye/chroniton) does. Both paths then pay once for a taken branch. With the mode off this works on both configurations of Ibex. With the mode on the paths are two cycles apart.

`control.divide` divides by a secret. On Ibex `opentitan` it takes 7 to 42 cycles with the mode off and 42 with it on, on CV32E40S 8 to 40 and 40. `control.misaligned-load` reads a word at a secret address that may not be aligned. It takes one cycle more there, with the mode off and on. Deutschmann and others proved this dependence for Ibex, and both manuals name it as a limit.

## A proof for Hazard3's sequential circuit

Without the fast multiplier Hazard3 multiplies and divides in one sequential circuit, `hazard3_muldiv_seq`. [formal/pair.sv](../formal/pair.sv) puts two copies of it side by side. They get the same operations in the same cycles, any sequence, with interruptions, and only the operands of `mul` and `mulhu` may differ. The claim is that both copies are ready in the same cycles.

- **`mul` and `mulhu`: proved for runs of any length**, by induction, for one and for two bits per cycle. A second check shows that such an operation does come to its last step, so the claim is not empty.
- **`mulh` and `mulhsu`: refuted**, as the manual says. The solver returns two pairs of operands for each, and the simulated core takes a different time for them, too.

The proof covers this circuit at the pinned commit. It says nothing about the rest of the core. [formal/prove.py](../formal/prove.py) runs it in under a minute.
