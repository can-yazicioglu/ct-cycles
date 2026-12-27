# How stable are the answers?

"Exposed" and "hidden" belong to a code in a setting, and not to the code alone. The main result is for one setting: Ibex `opentitan`, instruction cache off, memory without extra cycles, functions at an address that is 0 modulo 4. This page changes the setting. No other setting here exposes more codes. The example system in the Ibex repository has such memory by default (`examples/simple_system`), and lowRISC runs its test of the mode there on this configuration ([`dit_test`](sources.md#branches-and-the-timing-mode-of-these-cores)). The design of OpenTitan's chip keeps the code in slower memory ([sources](sources.md#documents)).

## Memory speed and core

The instruction memory takes 0 to 3 extra cycles for a fetch, as the first column says. All functions begin at 0 modulo 4. A field such as 23→26 (5/2) holds four numbers. The time depends on the secret in 23 of the 31 machine codes with the mode off and in 26 with it on. The mode exposes this in 5 codes and hides it in 2.

**Ibex `opentitan`.** The memory serves the fetches one by one and is busy until it has answered. Or it works as a pipeline: it accepts one in every cycle and answers each of them that much later, so that they overlap. The memories of a chip can work in yet another way. In the design of OpenTitan the core can have eight fetches under way, and its memories take two at a time ([sources](sources.md#documents)). Such a memory was tried and has no table here, because the code around the call counts much more there. With one extra cycle per fetch, one more instruction behind the call changes the difference for 23 of the 62 pairs of a code and a start address with the mode off, and for 21 with it on.

| Extra | One by one | Overlap |
| --- | --- | --- |
| 0 | 14→25 (14/3) | 14→25 (14/3) |
| 1 | 26→26 (2/2) | 24→28 (4/0) |
| 2 | 23→26 (5/2) | 28→28 (0/0) |
| 3 | 23→26 (5/2) | 28→28 (0/0) |

If fetches overlap, the code around the call counts as well ([method.md](method.md#the-system)). From one extra cycle on, another start program of the test bench can change some numbers under Overlap, and some of those that take several settings together.

**Ibex `opentitan` with slower data memory.** The data memory takes one cycle more as well. The fetches are served one by one.

| Extra | Slower data |
| --- | --- |
| 0 | 15→28 (13/0) |
| 1 | 27→27 (1/1) |
| 2 | 26→26 (2/2) |
| 3 | 26→26 (2/2) |

With the mode off and no extra cycle for fetches, the extra cost of a taken branch is one cycle lower there if a load or store stands right before the branch, unless the branch needs the loaded value. The core already fetches the target while it waits for the data.

**Ibex `opentitan` with a warm cache.** The instruction cache is on, and earlier calls with this secret and with others have filled it ([how](method.md#one-run)). With up to two extra cycles per fetch, served one by one, each of the 820 counts of the corpus is the one with the cache off and fast memory. The field is 14→25 (14/3). On slower memory this ends. With three extra cycles some counts are others, and with five the time of a call can depend on the call before it.

**CV32E40S.** The memory serves one fetch at a time. PC hardening is a protection against injected faults. With the mode off and fast memory, a branch that falls through costs two cycles with it and one without it ([costs](rule.md#the-costs)).

| Extra | PC hardening | Without it |
| --- | --- | --- |
| 0 | 14→25 (14/3) | 26→25 (2/3) |
| 1 | 26→23 (2/5) | 25→23 (3/5) |
| 2 | 25→23 (3/5) | 25→23 (3/5) |
| 3 | 25→23 (3/5) | 25→23 (3/5) |

These tables, and the warm cache with up to two extra cycles, are the 22 settings of this page. Without an extra cycle both columns of the first table are the same one.

- **In every setting the mode pushes the same way.** The difference is the time of the path on which more of the branches fall through, minus that of the other path ([exact definition](method.md#the-difference-between-two-paths)). In 28 of the 31 codes the mode raises it in all 22 settings. In the other 3 the two paths take the same time in every setting.
- **With the mode on and fast memory, the core does not matter.** Each of the 31 codes has the same difference on Ibex `opentitan` and on CV32E40S, with PC hardening and without it.
- **With the mode off it does.** With fast memory the 14 exposed codes need a core on which a branch that is not taken is exactly one cycle cheaper than a taken one. On CV32E40S without PC hardening it is two cycles cheaper. There all 14 differ in both states, and the mode exposes two others, `ct_csubq` and `ct_ghash_halve`. The 3 hidden codes are the same. The memory counts, too. With one to three extra cycles per fetch and no cache, at least 12 of the 14 differ with the mode off, on both cores and at both start addresses.
- **What one sees depends on the difference with the mode off.** Ibex with fast memory and the mode off is faster on the path that falls through in 4 codes, and equally fast on both in 17. With the cache off and one to three extra cycles per fetch that path is the faster one in 16 to 22 codes, on both cores, because a taken branch waits for a new fetch. In 13 to 22 codes the mode then turns the difference round, so that the other path is the faster one.
- **In no setting does the mode bring the number to zero**, and no manual promises that. At least 23 of the 31 codes differ with the mode on.
- **In the mean the mode makes the difference larger**, in every setting and at both start addresses. This is about its size, without the sign. In the main setting the mean size over the 31 codes goes from 1.7 to 3.8 cycles. The size grows in 25 of them, shrinks in 3 and stays in 3. 15 of the 31 codes belong to one function. If each of the nine functions counts once, the mean size goes from 1.3 to 2.6 cycles, and it grows in every setting as well. A mean over other code can look different.
- **Exposing is not the rule.** The mode exposes more codes than it hides in 9 settings, as many in 6 and fewer in 7. Four of the 9 repeat the main result: the warm cache, and CV32E40S with PC hardening.
- **The same code can change sides.** In the first table, one by one, Ibex hides 2 codes with one extra cycle per fetch. Both are among the 14 of the main setting. With two or three extra cycles it exposes the 3 that it hides there. On CV32E40S with PC hardening, all codes that are hidden with slower instruction memory are among the 14.
- **Three codes show no difference in total time** in any of the 22 settings. They are `ct_table_scan` of clang 15.0.6 at `O1`, `Os` and `Oz`. Every secret index executes the same number of instructions of each kind, only in another order. This study compares totals only.

Slower data memory was measured on Ibex only. If fetches overlap, the time of a call on CV32E40S can depend on the call before it. Some codes then have no single count, so this page has no table for it. Among those that have one, the mode can also push the other way, as in `ct_cmovznz_u64` of clang 17.0.6 at `Oz` with PC hardening and one extra cycle per fetch. A cold cache was not measured. With it the time of a call also depends on what ran before.

## Cores without a mode

A cell is one code at one start address. In how many of the 62 cells that branch on a secret the time depends on it:

| Extra cycles per fetch | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| Ibex `small` | 52 | 53 | 47 | 47 |
| Hazard3 without a branch predictor | 30 | 55 | 50 | 50 |
| Hazard3 with a branch predictor | 34 | 55 | 50 | 50 |

With fast memory a taken branch costs at least one cycle more on Hazard3 without its branch predictor, as on Ibex `opentitan` with the mode off, and at least two on Ibex `small`. With the predictor, the count is that of the third call with the same secret, and no branch jumps back between the calls. One that did would replace what the predictor remembers of the function, and some cells would have other differences ([tests/test_bench.py](../tests/test_bench.py)).

## Random dummy instructions

Above its lowest security level, OpenTitan's library switches the mode on together with random dummy instructions ([sources](sources.md#documents)). Ibex then puts instructions without effect between the real ones, at random places, and the same call can take another time each time. This is the main setting with the mode and the dummy instructions on, at their highest rate (the value after a reset) and at their lowest. Each of the 31 codes ran on two paths with 1,000 seeds for the random numbers. The table gives how many cycles longer the path on which more branches fall through takes in the mean, by the number of real instructions that it executes more:

| More instructions | Codes | No dummies | Highest rate | Lowest rate |
| --- | --- | --- | --- | --- |
| 0 | 6 | 0 | -1.8 to 0.4 | -1.1 to 1.3 |
| 1 | 7 | 1 | 4 to 9 | 1.4 to 1.9 |
| 2 | 2 | 2 to 3 | 10 to 16 | 3.3 |
| 3 | 1 | 5 | 21 | 6.5 |
| 4 | 10 | 4 to 5 | 28 to 43 | 5.9 to 9.0 |
| 8 | 5 | 12 | 60 to 64 | 16.9 to 17.6 |

The standard error of a mean is at most 2.5 cycles at the highest rate and 1.2 at the lowest.

**Dummy instructions make the path harder to see, and do not take the branch away.** Without them one call is always enough to tell the two paths of the 25 codes with a difference apart. With them, a guess from the time of a single call names the right path in 58 to 95 of 100 cases at the highest rate and in 76 to 100 at the lowest. Chance gives 50. The guess knows the times of 500 calls on each path from before. In the mean over many calls the difference stays. A path with more instructions gets more dummy instructions as well. At the highest rate the difference is 3 to 11 times as large as without them, while the whole call takes 4 to 7 times as long.

In the 6 codes whose two paths have equally many instructions the means stay within three standard errors of zero. So no difference was found, but a small one can be there. Equally many instructions are no rule, though. The two arms of `ct_add128`, 16 times in a row, take the same time with the mode on. With dummy instructions at the highest rate as well, they are 38 cycles apart in the mean (standard error 3). Two arms with the same instructions at the same place in a word took the same time with every seed tried ([tests/test_dummies.py](../tests/test_dummies.py)).

## The start address

A function with compressed instructions can begin at an address that is 0 or 2 modulo 4. The linker decides, and a change in another function can move the code. With memory that answers at once, 12 of the 31 codes have other differences at the other address on Ibex `opentitan`. With the mode on, 4 of them differ at only one of the two addresses. So a timing test of one build can pass and the next build fail without a change in this function. On a microcontroller with a cache, such a test can also report a difference that comes only from the code around the call ([sources](sources.md#what-constant-time-means)). J. Y. Xu built a tool that checks a program on Ibex for many base addresses at once, all of them multiples of 256. The place in a word stays the same there ([sources](sources.md#what-hardware-can-promise)).

Ibex `opentitan` fetches lines of eight bytes, so on slower memory a count can also depend on the address modulo 8. The functions here begin at 0 or 2 modulo 8.

The tables from above again, for functions that begin at 2. Ibex `opentitan`:

| Extra | One by one | Overlap |
| --- | --- | --- |
| 0 | 16→27 (12/1) | 16→27 (12/1) |
| 1 | 29→21 (1/9) | 26→27 (2/1) |
| 2 | 27→21 (1/7) | 28→27 (0/1) |
| 3 | 27→21 (1/7) | 25→27 (3/1) |

Ibex `opentitan` with slower data memory:

| Extra | Slower data |
| --- | --- |
| 0 | 16→24 (12/4) |
| 1 | 27→23 (3/7) |
| 2 | 22→21 (6/7) |
| 3 | 27→21 (1/7) |

CV32E40S:

| Extra | PC hardening | Without it |
| --- | --- | --- |
| 0 | 16→27 (12/1) | 26→27 (2/1) |
| 1 | 25→21 (3/7) | 25→21 (3/7) |
| 2 | 25→21 (3/7) | 25→21 (3/7) |
| 3 | 25→21 (3/7) | 25→21 (3/7) |

- With a warm cache the field is 16→27 (12/1) for up to two extra cycles per fetch, as with fast memory.
- In no setting does the mode move a difference down, and in every setting at least 21 of the 31 codes differ with the mode on.
- With the cache off and one to three extra cycles per fetch, one by one, the mode hides more codes than it exposes. The most are 9 against 1, on Ibex `opentitan` with one extra cycle.
- Two of the three codes that differ in none of the 22 settings at 0 do so here with one extra cycle per fetch, one by one: `ct_table_scan` at `Os` and `Oz`, on Ibex `opentitan` with the cache and the mode off, and on Hazard3.

## The functions

Nine of the 17 functions branch on a secret. The second column says in how many of their 20 builds. This is the main setting again. In a field such as 15 (9/0) the function has 15 codes that branch, and the mode exposes 9 of them and hides none.

| Function | Of 20 | Codes |
| --- | --- | --- |
| `ct_cmovznz_u64` copies one of two numbers of four 64-bit words | 20 | 15 (9/0) |
| `ct_add128` adds two 128-bit numbers | 20 | 3 (0/3) |
| `ct_sel_and_or` selects one of two words with a mask | 15 | 3 (3/0) |
| `ct_table_scan` reads one word of a table by reading all of them | 5 | 4 (0/0) |
| `ct_csubq` subtracts a constant if the result is not negative | 5 | 1 (0/0) |
| `ct_decompose_wrap` turns 44 into zero and leaves 0 to 43 | 5 | 1 (1/0) |
| `ct_ghash_halve` gives the upper half of a 128-bit number shifted right, with the lost bit worked back in | 5 | 1 (0/0) |
| `ct_xts_double` shifts a 128-bit number left and works the lost bit back in | 5 | 1 (1/0) |
| `ct_frommsg_bits` turns every bit of a message into zero or a constant | 2 | 2 (0/0) |

The other eight have no branch on a secret in any build: `ct_sel_xor`, `ct_cswap`, `ct_cmov_buf`, `ct_eq`, `ct_lt_mask`, `ct_is_zero_mask`, `ct_verify` and `ct_minmax`. The C code of all is in [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu/tree/v0.1.1/corpus/tierA). Its macros `CTM_BARRIER32` and `CTM_BARRIER64` do nothing in the 340 builds.

## The compiler

The main setting again, for each version of clang on its own. A code that two versions make is counted for both.

| clang | Codes that branch | Exposed / hidden |
| --- | --- | --- |
| 15.0.6 | 16 | 6/1 |
| 17.0.6 | 6 | 3/1 |
| 18.1.3 | 7 | 4/1 |
| 23.1.7 | 7 | 4/1 |

The oldest version makes 16 of the 31 codes, and no other version makes any of these. It branches in 9 of the 17 functions. The newer ones do so in 2 or 3: `ct_cmovznz_u64` and `ct_add128`, and with 18.1.3 and 23.1.7 also `ct_sel_and_or`. This is no trend to rely on. In whole libraries Liu and others found more such code with newer versions of clang in general, and fewer for 64-bit RISC-V at the usual levels ([sources](sources.md#compilers)).

## Path and time

The corpus has 196 cells of a code and a start address. In 62 of them the path, that is the sequence of executed instructions, depends on the secret. The table shows in how many of these the time depends on it as well. Memory answers at once.

| Core | Path and time | Only the path |
| --- | --- | --- |
| Ibex `small` | 52 | 10 |
| Ibex `opentitan`, mode off | 30 | 32 |
| Ibex `opentitan`, mode on | 52 | 10 |
| CV32E40S, mode off | 30 | 32 |
| CV32E40S, mode on | 52 | 10 |
| CV32E40S without PC hardening, mode off | 52 | 10 |
| CV32E40S without PC hardening, mode on | 52 | 10 |
| Hazard3 without a branch predictor | 30 | 32 |

The other 134 cells have one path for every secret, and in every setting of this page they have one time, too. In this corpus the time never depends on a secret unless the path does.
