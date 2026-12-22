# Claims and their evidence

Every claim stands word for word in the file named above it, with its numbers filled in from the results. `python3 tools/check_claims.py` checks that, and that no other number stands in these files. The script also writes this list.

## README.md

| Claim | Evidence |
|---|---|
| Constant-time C, a compiler and a RISC-V core with a timing mode. When does the mode hide a branch on a secret, and when does it expose it? | the question |
| Compilers sometimes turn constant-time C back into a branch on the secret. | docs/sources.md, Compilers |
| constant-time-mcu found this in 82 of 340 RV32IMC builds of 17 small functions. | results/summary.json, and the results of constant-time-mcu |
| Some RISC-V cores have a mode in which a branch costs the same whether it is taken or not. | docs/promises.md, The promises in short |
| This repository runs the builds on the public source code of such cores and counts every cycle. The 82 with a branch are 31 different machine codes. | results/summary.json, docs/method.md |
| On Ibex in its `opentitan` configuration, with the cache off, memory that answers at once and functions that begin on a word boundary, the mode exposes the branch in 14 of the 31 codes and hides it in 3. The 14 codes take the same time for both secrets until the mode is switched on. | results/summary.json, main result |
| The mode does what its manual says: the branch itself costs the same either way. What shows is the instructions that the branch skips. With the mode off, the extra cost of a taken branch can happen to make up for them. | docs/promises.md, docs/rule.md |
| Each line is one machine code. Its height is the extra time, in cycles, of the path on which the branch falls through. Lines with the same value lie side by side. | ctcycles/pairs.py, tools/make_figure.py |
| Codes with more than two paths are compared at two secrets (docs/method.md). | ctcycles/pairs.py |
| one line for each of 31 machine codes | results/differences.tsv |
| 14 lines start at zero and end at 1 or 4 cycles. 3 lines start at -1 and end at zero. 11 differ in both states and 3 in none. | results/differences.tsv |
| clang often turns a select into a branch over one move. | docs/rule.md, One function, step by step |
| With the mode off, skipping the move saves one cycle and the taken branch costs one more. Branch plus move, in cycles: | docs/rule.md, The costs |
| The two paths took the same time by coincidence, and the mode ends the coincidence. | docs/rule.md |
| Of the 14 codes, 7 execute one such branch and end 1 cycle apart. The other 7 execute 4 of them and end 4 cycles apart. | results/summary.json, exposed codes by executed branches on the secret |
| That a fixed cost per branch cannot hide which instructions run is no surprise. | docs/sources.md |
| What matters in practice: in this setting a timing test with the mode off passes 17 of the 31 codes, and 14 of these fail once the mode is on. These 14 are 38 of the 82 builds and come from 4 functions. | results/summary.json, main result |
| A rule that knows only the executed instructions and a short list of costs predicts every count of the corpus at this memory speed, as long as there is no cache and no branch predictor. | results/predictions.tsv, docs/rule.md |
| In how many of the 31 codes the time depends on the secret, with the mode off and on: | results/differences.tsv |
| The mode never clears the table. | results/differences.tsv |
| It does help where its manual says so: a division by a secret takes 7 to 42 cycles with the mode off and 42 with it on. | results/control/ibex-opentitan.tsv, control.divide |
| The 82 builds with a branch on the secret, in the setting of the figure: | results/repairs.tsv |
| A value barrier works where it hides the mask from the compiler, and costs 2 cycles in the median. It does not work in the 20 builds of `ct_add128`, where the compiler itself builds the branch when it splits a 64-bit comparison. | results/repairs.tsv, results/origin.tsv |
| Barrier and mode together hide this branch at one start address and not at another. | results/repairs.tsv, ct_add128 with asm_barrier |
| Written as a sum in 32-bit halves, the function needs no comparison and is 4 cycles faster. | repairs/add128_halves.c, results/repairs.tsv |
| treat a branch on a secret as an error in the binary, whatever the core promises. Hide the mask, compare nothing wider than a register, then read the machine code. Use the mode for division, and test in the state in which the product runs. | docs/repairs.md, A rule for firmware |
| In every run the outputs have to be right, and the core has to execute exactly the instructions that a separate model of RV32IMC expects. | ctcycles/bench.py, ctcycles/measure.py, tests/test_bench.py |
| Every branch on a secret was seen in both directions where that is possible. | tests/test_trace.py |
| The rule never sees a count. Its version for slower memory predicts 22,440 counts of the compiled programs. None is wrong. | results/predictions.tsv |
| A second simulator with a second evaluation, which share no code with the first, give the same count in all 47,976 cases. | crosscheck/compare.py |
| For the sequential multiplier of Hazard3 a proof covers all operands of `mul` and `mulhu`. | formal/prove.py, results/formal.json |
| 32 planted faults, on every layer, are each caught by the check named for them. | results/faults.tsv, python3 tools/plant_faults.py --table |
| On Ubuntu 24.04, in about a minute and without downloading a compiler: | Makefile, demo |
| `make check` repeats the tests and compares every number on this page with the results. `make all` measures everything again. | Makefile |
| This is a simulation of published source code with an ideal memory. It says nothing about finished chips, power, contention or fault attacks. | docs/method.md |
| A difference in cycles is not an attack, and nothing was attacked. | docs/method.md |
| It covers 17 functions, four versions of clang, five levels and total cycles. It makes no statement about current libraries. | docs/method.md, The programs |
| Deutschmann and others proved that the mode of Ibex makes a branch independent of its operands, and noted that it then allows balanced branches. The manual of CV32E40S lists every cost that the rule needs for that core. Dewald and others and Pouyanrad and others have the balance condition for processors with and without an extra cost for a taken branch. Architectural Mimicry balances code on RISC-V. | docs/sources.md, Related work |
| The cores and the compilers are fetched, not copied, and keep their own licences (THIRD_PARTY.md). | THIRD_PARTY.md |
| The table "readme_settings" | results/differences.tsv |
| The table "readme_repairs" | results/repairs.tsv |

## docs/rule.md

| Claim | Evidence |
|---|---|
| If the bit is 0, the branch is taken and skips one `mv`. If it is 1, the branch falls through and the `mv` runs. | programs/corpus.json, ct_sel_and_or.clang18-O1 |
| In 13 of the 14 codes whose difference appears with the mode, every branch on the secret skips exactly one instruction, and in 11 of these it is a move. | results/summary.json, codes whose branches skip |
| That cancels as long as both paths execute the same number of branches, which is the case for every pair of paths in the corpus. | tests/test_trace.py |
| A `mul` costs one cycle like other arithmetic, except on Ibex `small` with 3 and on Hazard3 without its fast multiplier with 34. | ctcycles/rule.py, results/cost/ |
| except the 34 cycles of a `mul` without its fast multiplier, which were read off a small program. | results/cost/hazard3-parameters.tsv |
| the programs `sweep.*` check branches over 0 to 8 instructions in every mix of widths and alignments. | ctcycles/assembly.py |
| From two extra cycles per fetch on, every difference in the corpus is a whole number of fetches, as long as there is no cache. | results/summary.json, differences that are no whole number of fetches |
| The simple rule is used for memory that answers at once, the replay for 0 to 3 extra cycles per fetch. | ctcycles/predict.py |
| With it, 302 of 582 counts of the corpus are wrong. | results/predictions.tsv |
| Of the 229 pairs of a barrier program and a start address, 213 hold machine code that the corpus does not have. | results/summary.json |
| The table "one_function" | ctcycles/rule.py, results/corpus/ibex-opentitan.tsv |
| The table "other_costs" | ctcycles/rule.py, results/cost/ |
| The table "branch_costs" | ctcycles/rule.py, results/cost/, results/sweep/ |
| The table "predictions" | results/predictions.tsv |

## docs/settings.md

| Claim | Evidence |
|---|---|
| code at an address that is 0 modulo 4. | docs/method.md |
| In how many of the 31 machine codes the time depends on the secret, with the mode off and on, at start address 0 modulo 4: | results/differences.tsv |
| In every setting at least 23 of the 31 codes still differ with the mode on. | results/differences.tsv |
| With no extra cycles behind it 45 of the 46 cells below have the same two differences as without a cache, with one extra cycle all 46. | results/summary.json, warm cache |
| Three codes show no difference in total time** as long as there is no cache and no branch predictor. | tests/test_report.py |
| In the first call between 26 and 31 of the 31 codes differ with the mode off | results/differences.tsv |
| In how many of the 46 cells that branch on a secret the time depends on it: | results/verdicts.tsv |
| On Hazard3 a taken branch costs one cycle more, as on Ibex `opentitan` with the mode off. Without its branch predictor all differences are the same as there, at every memory speed. | tests/test_report.py |
| 15 of the 31 codes can begin at an address that is 0 or 2 modulo 4. | results/summary.json, start address |
| 5 of the 15 have other differences at the other address on Ibex `opentitan`. In 3 of them the time differs at one of the two addresses only while the mode is on. | results/summary.json, start address |
| The corpus has 169 cells of a code and a start address. In 46 of them the path, that is the sequence of executed instructions, depends on the secret. | results/summary.json |
| The other 123 cells have one path for every secret, and in every setting that was measured they have one time, too. | results/verdicts.tsv, tests/test_report.py |
| The table "differences" | results/differences.tsv |
| The table "changes" | results/differences.tsv |
| The table "nomode" | results/verdicts.tsv |
| The table "cells" | results/verdicts.tsv |

## docs/repairs.md

| Claim | Evidence |
|---|---|
| The tables cover the 82 builds that branch on a secret, at start address 0 modulo 4. | results/repairs.tsv |
| It removes the branch in 62 of 82 builds. | results/repairs.tsv |
| from no cycle to 87 cycles more, 2 in the median. | results/repairs.tsv, asm_barrier |
| with every barrier, in all 20 builds. | results/repairs.tsv |
| Its optimised intermediate code contains no branch and no select in any of the 20 builds | results/origin.tsv |
| With barrier and mode together the difference is gone at start address 0, and it is back in all 15 builds that can begin at 2. | results/repairs.tsv |
| All four compilers turn this into code without a branch at all five levels. It is 4 cycles faster than the slower path of the original and never larger. | results/repairs.tsv, results/origin.tsv |
| also works in all 20 builds and is slightly larger. | results/repairs.tsv |
| 1. Treat | the numbering of a list |
| 2. Put | the numbering of a list |
| 3. Then | the numbering of a list |
| 4. Switch | the numbering of a list |
| The table "effects" | results/repairs.tsv |
| The table "prices" | results/repairs.tsv |

## docs/promises.md

| Claim | Evidence |
|---|---|
| 50 instructions on 300 pairs of operands each: all pairs of 14 structured values and 104 random pairs from a fixed seed. | ctcycles/assembly.py |
| at start address 0 modulo 4. | results/operand/ |
| With the mode on, each of the 50 instructions has one count on Ibex `opentitan` and on CV32E40S. | results/summary.json, instructions with more than one count |
| Every instruction of the Zkt list has one count on every core, except `mulh` and `mulhsu` on Hazard3 without its fast multiplier, as its manual says. | tests/test_report.py |
| 300 pairs are a sample. | ctcycles/assembly.py |
| On Ibex `opentitan` it takes 7 to 42 cycles with the mode off and 42 with it on, on CV32E40S 8 to 40 and 40. | results/control/ |
| **`mul` and `mulhu`: proved for runs of any length**, by induction, for one and for two bits per cycle. | results/formal.json |
| The solver returns two pairs of operands for each, and the simulated core takes a different time for them, too. | tests/test_formal.py |
| The table "operands" | results/operand/ |
| The table "controls" | results/control/ |

## docs/method.md

| Claim | Evidence |
|---|---|
| serves one word at a time and takes 1 + N cycles for it, with N from 0 to 3. With N = 0 the core gets one word per cycle. | bench/bench.cpp |
| bit 1 of `cpuctrl` | ctcycles/cores.py |
| bit 0 of `cpuctrl` | ctcycles/cores.py |
| 17 small functions written without a branch on a secret | programs/corpus.json |
| That makes 340 builds. | programs/corpus.json |
| The 340 builds hold 98 different ones, and the 82 builds that branch on a secret hold 31. (They are 36 object files, because some differ only in what is not code.) | results/summary.json |
| A code can begin at an address that is 0 or 2 modulo 4. Code from clang 15.0.6 asks for 0. This gives 169 cells of a code and a start, 46 of them with a branch on a secret. | results/summary.json |
| where an earlier branch already fixes the outcome of 14 later ones. There all 16 values of the secret were run. | tests/test_trace.py |
| There index 0 is compared with index 15, and a message of zeros with a message of ones. | ctcycles/pairs.py |
