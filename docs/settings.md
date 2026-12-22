# How stable are the answers?

The main result holds for one setting: Ibex `opentitan`, instruction cache off, memory without extra cycles, code at an address that is 0 modulo 4. This page changes one thing at a time.

## Memory speed, cache and core

In how many of the 31 machine codes the time depends on the secret, with the mode off and on, at start address 0 modulo 4:

| Extra cycles per fetch | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| Ibex `opentitan` | 14 → 25 | 26 → 26 | 23 → 26 | 23 → 26 |
| the same, cold cache | 31 → 28 | 30 → 26 | 26 → 25 | 27 → 26 |
| the same, warm cache | 14 → 25 | 14 → 25 | 17 → 23 | 19 → 26 |
| CV32E40S | 14 → 25 | 26 → 23 | 25 → 23 | 25 → 23 |
| CV32E40S without PC hardening | 26 → 25 | 25 → 23 | 25 → 23 | 25 → 23 |

In how many of them the mode exposes a difference that was zero, and in how many it hides one:

| Extra cycles per fetch | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| Ibex `opentitan` | 14 / 3 | 2 / 2 | 5 / 2 | 5 / 2 |
| the same, cold cache | 0 / 3 | 1 / 5 | 5 / 6 | 4 / 5 |
| the same, warm cache | 14 / 3 | 14 / 3 | 13 / 7 | 12 / 5 |
| CV32E40S | 14 / 3 | 2 / 5 | 3 / 5 | 3 / 5 |
| CV32E40S without PC hardening | 2 / 3 | 3 / 5 | 3 / 5 | 3 / 5 |

- **The mode never clears the table.** In every setting at least 23 of the 31 codes still differ with the mode on.
- **How often a difference appears depends on the speed of the memory.** With memory that answers at once, a branch over one short instruction costs nothing, and the mode uncovers it. A warm cache looks almost the same to the core. With no extra cycles behind it 45 of the 46 cells below have the same two differences as without a cache, with one extra cycle all 46. With slower memory and no cache most codes already differ with the mode off, because a taken branch then throws away words that are on their way. The mode still changes the size and often the sign.
- **Three codes show no difference in total time** as long as there is no cache and no branch predictor. They are `ct_table_scan` of clang 15.0.6 at `-O1`, `-Os` and `-Oz`. Every secret index executes the same number of instructions of each kind, only in another order. The total is the same, the moment of the odd branch is not. This study compares totals only.
- **A cold cache leaves few codes without a difference.** In the first call between 26 and 31 of the 31 codes differ with the mode off, because two paths load different lines.

## Cores without a mode

A cell is one code at one start address. In how many of the 46 cells that branch on a secret the time depends on it:

| Extra cycles per fetch | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| Ibex `small` | 41 | 42 | 37 | 37 |
| Hazard3 without a branch predictor | 22 | 41 | 38 | 38 |
| Hazard3 with a branch predictor, second call | 25 | 41 | 38 | 38 |

On Hazard3 a taken branch costs one cycle more, as on Ibex `opentitan` with the mode off. Without its branch predictor all differences are the same as there, at every memory speed. On Ibex `small` a taken branch costs two cycles more.

## The start address

15 of the 31 codes can begin at an address that is 0 or 2 modulo 4. The linker decides, and a change in another function can move the code. With memory that answers at once, 5 of the 15 have other differences at the other address on Ibex `opentitan`. In 3 of them the time differs at one of the two addresses only while the mode is on. `ct_add128` is one of them. A timing test of one build can pass and the next build fail without a change in this function.

## Path and time

The corpus has 169 cells of a code and a start address. In 46 of them the path, that is the sequence of executed instructions, depends on the secret. The table shows in how many of these the time depends on it as well. Memory answers at once.

| Core | Path and time | Only the path |
| --- | --- | --- |
| Ibex `small` | 41 | 5 |
| Ibex `opentitan`, mode off | 22 | 24 |
| Ibex `opentitan`, mode on | 39 | 7 |
| CV32E40S, mode off | 22 | 24 |
| CV32E40S, mode on | 39 | 7 |
| CV32E40S without PC hardening, mode off | 41 | 5 |
| CV32E40S without PC hardening, mode on | 39 | 7 |
| Hazard3 without a branch predictor | 22 | 24 |

The other 123 cells have one path for every secret, and in every setting that was measured they have one time, too. In this corpus the time never depends on a secret unless the path does.
