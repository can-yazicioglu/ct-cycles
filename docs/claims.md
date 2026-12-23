# Claims and their evidence

Every claim is in the file named above it, word for word, with its measured numbers filled in from the results. `python3 tools/check_claims.py` checks that, and that these files hold no other number in digits. The script also writes this list.

## README.md

| Claim | Evidence |
|---|---|
| Constant-time C, a compiler and a RISC-V core with a timing mode. When does the mode hide a branch on a secret, and when does it expose it? | the question |
| Compilers sometimes turn constant-time C back into a branch on the secret. | docs/sources.md, Compilers |
| An earlier repository of the same author, constant-time-mcu, found this in 82 of 340 RV32IMC builds of 17 small functions. | results/summary.json, and the results of constant-time-mcu |
| The cores Ibex and CV32E40S have a mode for data-independent timing (`data_ind_timing`, `dataindtiming`), in which a branch that falls through costs as much as a taken one. | docs/promises.md, The promises in short |
| This repository simulates them from their public source code and counts cycles. | docs/method.md |
| With the mode on a branch costs the same either way. What is left is the work behind it. So the mode hides a branch whose two sides take equally long. | docs/rule.md, When the mode hides a branch |
| It exposes a branch that skips exactly as much work as a taken branch costs extra, because the two cancel only while the mode is off. | docs/rule.md, One function, step by step |
| The 82 builds are 31 different machine codes. | results/summary.json, docs/method.md |
| On Ibex in its `opentitan` configuration, with the cache off, memory that answers at once and functions that begin on a word boundary, the mode exposes the branch in 14 of the 31 codes (38 builds) and hides it in 3 (20 builds). Another 11 codes differ in both states, and 3 in neither. | results/summary.json, main result |
| This is no fault of the mode. The manuals promise the same cost for a branch, taken or not, and nothing about the work behind it (docs/promises.md). | docs/promises.md, The promises in short |
| The branch is there in both states. The mode only changes whether the total time shows it. | docs/promises.md, tests/test_trace.py |
| Each line is one machine code. Its height is the extra time, in cycles, of the path on which the branch falls through. In a sum the coloured lines come first. | ctcycles/pairs.py, tools/make_figure.py |
| Codes with more than two paths are compared at two secrets (docs/method.md). | ctcycles/pairs.py |
| one line for each of 31 machine codes | results/differences.tsv |
| 14 lines start at zero and end at 1 or 4 cycles. 3 lines start at -1 and end at zero. 11 differ in both states and 3 in none. | results/differences.tsv |
| clang often turns a select into a branch over one move. | docs/rule.md, One function, step by step |
| With the mode off, skipping the move saves one cycle and the taken branch costs one more. Branch plus move, in cycles: | docs/rule.md, The costs |
| The two paths took the same time by coincidence, and the mode ends the coincidence. | docs/rule.md |
| One function, `ct_cmovznz_u64`, accounts for 9 of the 14 codes. | results/summary.json, exposed codes by function |
| The 3 hidden codes, all `ct_add128`, are another coincidence. With slower memory and no cache none of them stays hidden. | docs/rule.md, results/summary.json, hidden codes that stay hidden |
| Two sides with the same instructions would be a better reason, but none of the 31 codes has them (docs/rule.md). | docs/rule.md, results/arms/, tests/test_trace.py |
| That a fixed cost per branch cannot hide which instructions run is no surprise. | docs/sources.md |
| But here a timing test with the mode off passes 17 of the 31 codes, and 14 of these fail once the mode is on. | results/summary.json, main result |
| In how many of the 31 codes the time depends on the secret: | results/summary.json, start 0 by setting |
| Memory serves one fetch at a time, unless fetches overlap. PC hardening guards against injected faults. | docs/method.md, The system |
| In no setting does the mode bring the number to zero. | results/summary.json, start 0 by setting |
| Each of the four compiler versions makes codes of both kinds. | results/summary.json, main result by compiler |
| The mode does help where its manual says so. On Ibex a call that divides by a secret takes 7 or 42 cycles with the mode off and always 42 with it on (docs/promises.md). | results/control/ibex-opentitan.tsv, control.divide |
| The 82 builds with a branch on the secret, in the setting of the figure: | results/repairs.tsv |
| A value barrier hides the mask from the compiler. With the mode off it costs 2 cycles in the median and up to 87. It does not help `ct_add128`, whose branch comes from splitting a 64-bit comparison. There the 0 with the mode on is the coincidence from above. | results/repairs.tsv, results/origin.tsv, docs/repairs.md |
| Added in 32-bit halves, the function has no comparison and gets faster (docs/repairs.md). | repairs/add128_halves.c, results/repairs.tsv, docs/repairs.md |
| treat a branch on a secret as an error in the binary, whatever the core promises. Hide the mask, compare nothing wider than a register, then read the machine code. Use the mode for division, and test in the state in which the product runs. | docs/repairs.md, A rule for firmware |
| Every run gives the right output and executes exactly the instructions that a separate model expects. | ctcycles/bench.py, ctcycles/measure.py, tests/test_bench.py |
| One rule knows only the executed instructions and a few costs. A second one also replays how a core fetches. They predict 13,616 counts for fast memory and 68,080 for every speed. None is wrong, and `make fresh SEED=7` tries new random programs (docs/rule.md). | results/predictions.tsv, tools/fresh_programs.py |
| A second simulator and a second evaluation share no code with the first. For Ibex `opentitan` and CV32E40S with fast memory, and for overlapping fetches on Ibex, all 57,722 counts are equal. | crosscheck/compare.py |
| 37 planted faults, on every layer, are each caught by the check named for them. | results/faults.tsv, python3 tools/plant_faults.py --table |
| On Ubuntu 24.04, without a compiler for RISC-V: | Makefile, demo |
| The demo takes one to two minutes. `make check` runs the tests and compares the numbers on this page with the results (about five minutes). `make verify` measures everything again (about an hour). | Makefile |
| This is a simulation of published source code with an ideal memory. It says nothing about finished chips, power, contention or fault attacks. | bench/bench.cpp, docs/method.md, What this does not show |
| A difference in cycles is not an attack, and nothing was attacked. The observer sees only the total time. | docs/method.md, What this does not show |
| `opentitan` is the name of a configuration of Ibex. No OpenTitan firmware was tested. The random dummy instructions of both cores were off. | ctcycles/cores.py, docs/method.md, The system |
| In 22 of the 31 codes the secret also chooses data addresses. Here all addresses are equally fast, so this does not show. | results/summary.json, docs/method.md, Paths and secrets |
| It covers 17 functions, four versions of clang and five levels. GCC was not tried, and nothing is said about current libraries. | docs/method.md, The programs |
| Schneider and others found such branches in cryptographic libraries, and four functions here follow their examples. Frank Denis showed how clang makes them for RV32, and how to avoid them. Deutschmann and others proved for the two-stage pipeline of Ibex that the mode makes a branch independent of its operands, and noted that it then allows balanced branches. Dewald and others and Pouyanrad and others have the balance condition for processors with and without an extra cost for a taken branch. | docs/sources.md, Related work |
| The cores and compilers are fetched and keep their own licences (THIRD_PARTY.md). | THIRD_PARTY.md |
| The table "branch_plus_move" | ctcycles/rule.py, results/cost/ |
| The table "readme_settings" | results/corpus/ |
| The table "readme_repairs" | results/repairs.tsv |

## docs/rule.md

| Claim | Evidence |
|---|---|
| If the bit is 0, the branch is taken and skips one `mv`. If it is 1, the branch falls through and the `mv` runs. | programs/corpus.json, ct_sel_and_or.clang18-O1 |
| In 13 of the 14 codes whose difference appears with the mode, every branch on the secret skips exactly one instruction, and in 11 of these it is a move. | results/summary.json, codes whose branches skip |
| 7 of the 14 execute one branch on the secret and end 1 cycle apart. The other 7 execute 4 and end 4 cycles apart. | results/summary.json, exposed codes by executed branches on the secret |
| That cancels as long as both paths execute the same number of branches, which is the case for every pair of paths in the corpus. | tests/test_trace.py |
| A `mul` costs one cycle like other arithmetic, except on Ibex `small` with 3 and on Hazard3 without its fast multiplier with 34. | ctcycles/rule.py, results/cost/ |
| except the 34 cycles of a `mul` without its fast multiplier, which were read off a small program. | results/cost/hazard3-parameters.tsv |
| The 3 hidden codes are `ct_add128`. One side executes `sltu` and a jump, the other `lw` and `sltu`. While memory answers at once that is 1 + 2 cycles against 1 + 1 + 1, because the `sltu` has to wait one cycle for the loaded value. | programs/corpus.json, ctcycles/rule.py |
| No code of the corpus has two such arms. | tests/test_trace.py |
| 600 programs try this. They have 30 arms of one to 13 instructions, among them loads, multiplications and divisions, and place the two copies of an arm at every pair of even addresses modulo 8. | ctcycles/assembly.py, results/arms/ |
| CV32E40S without PC hardening gives the same numbers. With the mode off, two arms at the same address modulo 4 never take the same time. | results/summary.json, equal arms |
| With the cache on none of these conditions is enough. Even with the same address modulo 8 and the same words behind, both paths take the same time in 304 of 480 cases in the first call and in 382 of 480 in the second. | results/summary.json, equal arms |
| the programs `sweep.*` check branches over 0 to 8 instructions, for every width of the branch, of the skipped instructions and of the target, at both start addresses. | ctcycles/assembly.py |
| From two extra cycles per fetch on, every difference in the corpus is a whole number of fetches, as long as there is no cache and fetches do not overlap. | results/summary.json, differences that are no whole number of fetches |
| The simple rule is used for memory that answers at once, the replay for 0 to 3 extra cycles per fetch. | ctcycles/predict.py |
| With it, 302 of 582 counts of the corpus are wrong. | results/predictions.tsv |
| They are 100 sequences | ctcycles/assembly.py, random_programs |
| Of the 229 pairs of a barrier program and a start address, 16 have the machine code of a plain build. | results/summary.json |
| The table "one_function" | ctcycles/rule.py, results/corpus/ibex-opentitan.tsv |
| The table "other_costs" | ctcycles/rule.py, results/cost/ |
| The table "branch_costs" | ctcycles/rule.py, results/cost/, results/sweep/ |
| The table "equal_arms" | results/arms/ |
| The table "predictions" | results/predictions.tsv |

## docs/settings.md

| Claim | Evidence |
|---|---|
| code at an address that is 0 modulo 4. | docs/method.md |
| The instruction memory takes 0 to 3 extra cycles for a fetch, as the first column says. All functions begin at 0 modulo 4. A field such as 14→25 (14/3) says that the time depends on the secret in 14 of the 31 machine codes with the mode off and in 25 with it on, that the mode exposes this in 14 codes, and that it hides it in 3. | bench/bench.cpp, results/corpus/ |
| On a slower memory that allows this, the mode exposes 4 codes with one extra cycle and none with two or three, and it hides none. | results/summary.json, start 0 by setting |
| At least 23 of the 31 codes differ with the mode on in every field. | results/corpus/ |
| The mode hides 3 codes in the main setting, all of them `ct_add128`. With slower memory and no cache it hides none of these. The 2 codes that Ibex hides with one fetch at a time are others. | results/summary.json, hidden codes that stay hidden |
| Of the 46 cells below, 45 have the same two differences as without a cache if the memory behind it answers at once, and all 46 with one extra cycle. With two and three extra cycles it is 39 and 31. | results/summary.json, warm cache |
| Three codes show no difference in total time** as long as there is no cache and no branch predictor. | tests/test_report.py |
| The two columns with a cache hold for functions that begin at 0 modulo 8. At 4 modulo 8, which was not measured, | bench/layout.h, CODE_BASE |
| In the first call between 28 and 31 of the 31 codes differ with the mode off | results/corpus/ |
| In how many of the 46 cells that branch on a secret the time depends on it: | results/verdicts.tsv |
| On Hazard3 a taken branch costs one cycle more, as on Ibex `opentitan` with the mode off. Without its branch predictor all differences are the same as there, at every memory speed. | tests/test_report.py |
| 15 of the 31 codes can begin at an address that is 0 or 2 modulo 4. | results/summary.json, start address |
| 5 of the 15 have other differences at the other address on Ibex `opentitan`. With the mode on, 3 of them differ at only one of the two addresses. Two of these are `ct_add128`. | results/summary.json, start address |
| If all 15 begin at 2 modulo 4, the mode exposes 13 of the 31 codes and hides 2. | results/summary.json, start address |
| The oldest version makes 16 of the 31 codes, and no other version makes any of these. It branches in 9 of the 17 functions. The newer ones do so in 2 or 3: | results/summary.json, main result by compiler |
| The corpus has 169 cells of a code and a start address. In 46 of them the path, that is the sequence of executed instructions, depends on the secret. | results/summary.json |
| The other 123 cells have one path for every secret, and in every setting that was measured they have one time, too. | results/verdicts.tsv, tests/test_report.py |
| The table "Ibex without its cache" | results/corpus/ |
| The table "Ibex with its cache" | results/corpus/ |
| The table "CV32E40S" | results/corpus/ |
| The table "nomode" | results/verdicts.tsv |
| The table "compilers" | results/summary.json, main result by compiler |
| The table "cells" | results/verdicts.tsv |

## docs/repairs.md

| Claim | Evidence |
|---|---|
| The tables cover the 82 builds that branch on a secret, at start address 0 modulo 4. | results/repairs.tsv |
| It removes the branch in 62 of 82 builds. | results/repairs.tsv |
| from no cycle to 87 cycles more, 2 in the median. | results/repairs.tsv, asm_barrier |
| with every barrier, in all 20 builds. | results/repairs.tsv |
| Its optimised intermediate code contains no branch and no select in any of the 20 builds | results/origin.tsv |
| It takes the difference away from 20 of these builds, all of `ct_add128`, and in 38 others the total time shows the branch only with the mode on. | results/summary.json, main result in builds and functions |
| With barrier and mode together the difference is gone at start address 0 as long as memory answers at once. It is back in all 15 builds that can begin at 2, and with slower memory and no cache in all 20. | results/repairs.tsv, results/summary.json, ct_add128 with a barrier |
| begin at the same address modulo 4 and end with a jump | results/arms/, docs/rule.md |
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
| at start address 0 modulo 4 and with memory that answers at once. | results/operand/ |
| With the mode on, each of the 50 instructions has one count on Ibex `opentitan` and on CV32E40S. | results/summary.json, instructions with more than one count |
| Of the 50 instructions, each one on the Zkt list has one count on every core, except `mulh` and `mulhsu` on Hazard3 without its fast multiplier, as its manual says. | tests/test_report.py |
| 300 pairs are a sample. | ctcycles/assembly.py |
| On Ibex `opentitan` a call takes 7 or 42 cycles with the mode off and always 42 with it on, on CV32E40S 8 to 40 and always 40. | results/control/ |
| The second goes to +2, +3 and +4 cycles for one, two and three extra cycles per fetch, on Ibex `opentitan` and on CV32E40S at start address 0 modulo 4. | results/control/, control.equal-arms |
| **`mul` and `mulhu`: proved for runs of any length**, by induction, for one and for two bits per cycle. | results/formal.json |
| The solver returns two pairs of operands for each, and the simulated core takes a different time for them, too. | tests/test_formal.py |
| The table "operands" | results/operand/ |
| The table "controls on Ibex" | results/control/ |
| The table "controls on CV32E40S" | results/control/ |

## docs/method.md

| Claim | Evidence |
|---|---|
| serves one word at a time and takes 1 + N cycles for it, with N from 0 to 3. With N = 0 the core gets one word per cycle. | bench/bench.cpp |
| The memory then accepts one in every cycle and answers each of them 1 + N cycles later. With N = 0 both memories are the same. | bench/bench.cpp, tests/test_report.py |
| bit 1 of `cpuctrl` | ctcycles/cores.py |
| bit 0 of `cpuctrl` | ctcycles/cores.py |
| 17 small functions written without a branch on a secret | programs/corpus.json |
| That makes 340 builds. | programs/corpus.json |
| The 340 builds hold 98 different ones, and the 82 builds that branch on a secret hold 31. (They are 36 object files, because some differ only in what is not code.) | results/summary.json |
| A code can begin at an address that is 0 or 2 modulo 4. Code from clang 15.0.6 asks for 0. This gives 169 cells of a code and a start, 46 of them with a branch on a secret. | results/summary.json |
| In 22 of the 31 codes, which are 45 of the 82 builds, the sequence of data addresses depends on the secret. | results/summary.json, branching codes whose data addresses depend on the secret |
| where an earlier branch already fixes the outcome of 14 later ones. There all 16 values of the secret were run. | tests/test_trace.py |
| For random operands this happens about once in 2^32 calls. | programs/corpus.json, ct_add128 |
| In `ct_frommsg_bits` the path depends on the top bits of four message bytes, and 12 of the 16 patterns were run. | tests/test_trace.py |
| index 0 is compared with index 15, and a message of zeros with a message of ones. In three codes of `ct_table_scan` both of these paths fall through equally often. There the difference is the count for index 15 minus the count for index 0. | ctcycles/pairs.py |
| By that rule each of the 31 codes fails in both states of the mode | tests/test_trace.py |
