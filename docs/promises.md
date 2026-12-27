# What the cores promise about timing

This page compares what the manuals of the three cores say about timing with what the simulation shows. [sources.md](sources.md) names their versions.

## The promises in short

- **Ibex with `SecureIbex`** (`security.rst`): with `data_ind_timing` set, the execution time and the power consumption of all instructions shall not depend on input data. Three changes are named. A branch acts the same taken or not, and multiplication by zero or one and division by zero no longer end early. The manual does not mention Zkt.
- **CV32E40S** (`xsecure.rst`): with `dataindtiming` set, the execution times of all instructions do not depend on the input data. Division, remainder and branches are named, which then have a fixed latency. Zkt holds always (`intro.rst`).
- **Hazard3** (`introduction.adoc`): Zkt if it has no M extension, or if `MUL_FAST` and `MULH_FAST` are both set. Otherwise all of Zkt except `mulh` and `mulhsu`.

Zkt is a part of the RISC-V scalar cryptography extensions. It lists instructions whose time must not depend on their data. For RV32 with M and C these are nearly all arithmetic and logic instructions and the four multiplications. Loads, stores and conditional branches are excluded, and division is not on the list. This repository looks at time only, not at power. The manuals of Ibex and CV32E40S add what such a mode is good for: it becomes harder for an observer to infer secret data from the time. What it does for a branch on a secret that the compiler made is a question of its own. The [README](../README.md) answers it for one corpus.

**What the manuals leave open, and say so**
- Ibex: data addresses that are not aligned, the instruction cache, the memory from which it fetches, and the optional branch predictor.
- CV32E40S: data addresses that are not aligned, stores to bufferable memory with wait states, and one more cycle for a branch or jump to a wide instruction that is not aligned. It names alignment rules for branch targets and data as a remedy.
- Hazard3: the alignment of instructions, and waiting for the bus.

**What to know besides**
- These are modes in which a branch costs the same either way. NEORV32, another open core, has such branches as an option when it is built ([sources](sources.md#branches-and-the-timing-mode-of-these-cores)). It is not measured here. DOIT of Intel and DIT of Arm promise something else. Each covers a list of instructions, and the rules of constant-time code stay in force ([sources](sources.md#what-hardware-can-promise)).
- No manual of a core says anything about the instructions that a branch skips. The ISA manual leaves them to the software: by its rules for audits, a branch on a secret is a violation of its own ([sources](sources.md#documents)).
- That a branch costs the same either way with the mode on was proved for an older version of the `small` configuration of Ibex with the timing mode built in. Deutschmann and others did this, and the same for its arithmetic, multiplications, divisions and jumps. VerIFI, another method, agrees for `beq` and `bne`. The developers of CV32E40S have assertions that with the mode on every branch is handled as a taken one, and that it leaves at least two cycles empty. The second kind leaves out a branch right after a load or store. The developers of Ibex have a test for this, a branch with two arms that differ in one register only (`dit_test`). Their proof of the core against the Sail model of the ISA is for a configuration without the mode ([sources](sources.md#branches-and-the-timing-mode-of-these-cores)).
- For Ibex `opentitan` and CV32E40S there is a proof here, for branches to the next instruction ([proof.md](proof.md)), and there are measurements. The random programs of [rule.md](rule.md) put branches between loads, stores, multiplications and other branches. Both rules assume that the two directions cost the same with the mode on, and miss none of their counts. Copies of 19 of these programs have every branch leading to the next instruction, and a secret still decides directions. With the mode on no count of these copies depended on the secret, in any setting of [settings.md](settings.md), with a warm cache tried on a few of them ([tests/test_bench.py](../tests/test_bench.py)).
- Leakage contracts are a precise way to say what the time of a core can show ([sources](sources.md#what-hardware-can-promise)). Wang and others verified, for unprivileged instructions that are not compressed, and without exceptions, interrupts and debug mode, that the time of the `small` Ibex without the mode shows nothing but the sequence of executed instructions, the outcome of branches, whether a divisor is zero and whether a data address is aligned. By its manual the mode takes the outcome and the divisor off this list, and for `opentitan` [proof.md](proof.md) confirms this. The sequence stays on it, and a branch on a secret changes it, unless it leads to the next instruction. For every other branch the sequence already shows the outcome, so there the mode changes nothing in such a contract. Mohr and others list the outcome as an item of its own, and by its manual the mode takes this item away. The observer of Wang and others sees when each instruction retires. The one here sees the total time of a call only.
- Even if a branch costs the same either way, the next instruction can take one cycle more on one side. This happens where it is wide and not aligned. CV32E40S names this cycle. The security page of Ibex leaves the details of fetch timing to the memory system, and its page on fetching says that an instruction across two words takes two fetches (`instruction_fetch.rst`).

## What was measured

50 instructions on 300 pairs of operands each: all pairs of 14 structured values and 104 random pairs from a fixed seed. Where there is a result, the next instruction uses it. The table shows the least and the most cycles for the instructions with more than one count, at start address 0 modulo 4 and with memory that answers at once. The store that starts the clock, the call, the next instruction and the return are included. CV32E40S has PC hardening on, as after reset.

| Core | Instructions with more than one count |
| --- | --- |
| Ibex `small` | `div` `divu` `rem` `remu` 9 or 44, branches 8 or 10 |
| Ibex `opentitan`, mode off | `div` `divu` `rem` `remu` 8 or 43, branches 7 or 8 |
| Ibex `opentitan`, mode on | none |
| CV32E40S, mode off | `div` `divu` `rem` `remu` 9 to 41, branches 8 or 9 |
| CV32E40S, mode on | none |
| Hazard3 with a fast multiplier | `div` `rem` 25 or 26, branches 7 or 8 |
| Hazard3 without one | `mulh` `mulhsu` 40 to 43, `div` `rem` 41 or 42, branches 7 or 8 |

- With the mode on, each of the 50 instructions has one count on Ibex `opentitan` and on CV32E40S.
- Of the 50 instructions, each one on the Zkt list has one count on every core, except `mulh` and `mulhsu` on Hazard3 without its fast multiplier, as its manual says.
- The one cycle of `div` and `rem` on Hazard3 corrects a sign, as its manual says. With two bits per cycle the manual gives them 18 or 19 cycles (`instruction_timings.adoc`), and the simulation 19 or 20.
- The manual of Ibex gives a division 2 cycles for the divisor zero and 37 otherwise (`instruction_decode_execute.rst`), and so does the simulation of both configurations with the mode off. Its table of stall cycles says 1 and 37, where 1 and 36 would fit (`pipeline_details.rst`).
- 300 pairs are a sample. For Ibex `opentitan` and CV32E40S with the mode on there is a proof ([proof.md](proof.md)), and for one circuit of Hazard3 there is another, see below.

The branches in this test lead to the next instruction. Nothing is skipped, and both directions go on with the same code.

## Controls

Small programs. The tables show how many cycles longer the path takes on which the branch falls through, with memory that answers at once and at both start addresses. The rule gives the same numbers. An arrow leads from the mode off to the mode on.

| Control on Ibex | `small` | `opentitan` |
| --- | --- | --- |
| branch to the next instruction | -2 | -1→0 |
| two arms with the same work | -2 | -1→0 |
| padded for one cycle more | -1 | 0→+1 |
| padded for two cycles more | 0 | +1→+2 |
| padded with a branch that is always taken | 0 | 0→+2 |

| Control on CV32E40S | with PC hardening | without it |
| --- | --- | --- |
| branch to the next instruction | -1→0 | -2→0 |
| two arms with the same work | -1→0 | -2→0 |
| padded for one cycle more | 0→+1 | -1→+1 |
| padded for two cycles more | +1→+2 | 0→+2 |
| padded with a branch that is always taken | +1→+2 | 0→+2 |

The first row is a branch with nothing to skip. In the second the two arms do the same work in two ways, one with a jump and one with two nops. With the mode on, both rows are zero. With slower instruction memory that serves one fetch at a time, and no cache, only the first one stays so. The second goes to +2, +3 and +4 cycles for one, two and three extra cycles per fetch, on Ibex `opentitan` and on CV32E40S at start address 0 modulo 4. [rule.md](rule.md#when-the-mode-hides-a-branch) says more about such arms.

The other three rows are padded so that the arms make up for a taken branch that costs more. Each of them is balanced on some core with the mode off, and none is with the mode on. The compilers of GhostRider, for a RISC-V processor, and of SecDivCon, for a Cortex-M0, pad arms like this on purpose ([sources](sources.md#balanced-branches)). The last row pads one arm with a branch that is always taken, as the example `branch-padding` of [Chroniton](https://github.com/anishathalye/chroniton) does. Both paths then pay once for a taken branch. With the mode off, this works on both configurations of Ibex. With the mode on, the paths are two cycles apart.

`control.divide` is a function that divides by a secret. Ibex ends early only if the divisor is zero. With memory that answers at once and at start address 0 modulo 4, a call takes 7 or 42 cycles on Ibex `opentitan` with the mode off and always 42 with it on, on CV32E40S with PC hardening 8 to 40 and always 40. `control.misaligned-load` reads a word at a secret address that may not be aligned. On Ibex, and on CV32E40S with PC hardening, the call then takes one cycle more while memory answers at once, with the mode off and on. On CV32E40S without PC hardening it takes 7 cycles either way, because the `ret` right after the longer load takes one cycle less. Deutschmann and others proved this dependence for Ibex, and both manuals name it as a limit.

## A proof for Hazard3's sequential circuit

This proof is about Hazard3's promise, which leaves out `mulh` and `mulhsu`, and not about branches. The one in [proof.md](proof.md) is about them. Without the fast multiplier Hazard3 multiplies and divides in one sequential circuit, `hazard3_muldiv_seq`. By the manual `mul` and `mulhu` still take a fixed time there, and `mulh` and `mulhsu` do not. A sample of operands cannot show that a time is fixed.

[formal/pair.sv](../formal/pair.sv) puts two copies of the circuit side by side, as Iodine, Xenon and UPEC-DIT do with whole designs ([sources](sources.md#what-hardware-can-promise)). They get the same operations in the same cycles, any sequence, with interruptions, and only the operands of `mul` and `mulhu` may differ. The claim is that both copies are ready in the same cycles. The Ibex repository holds assertions on the number of cycles of its own multiplier and divider ([sources](sources.md#branches-and-the-timing-mode-of-these-cores)).

- **`mul` and `mulhu`: proved for runs of any length**, by induction, for one and for two bits per cycle. A second check shows that such an operation does come to its last step, so the claim is not empty.
- **`mulh` and `mulhsu`: refuted**, as the manual says. The solver returns two pairs of operands for each, and the simulated core takes a different time for them, too.

The proof covers this circuit at the pinned commit. It says nothing about the rest of the core. [formal/prove.py](../formal/prove.py) runs it in one to three minutes.
