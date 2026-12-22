# How stable are the answers?

The main result holds for one setting: Ibex `opentitan`, instruction cache off, memory without extra cycles, code at an address that is 0 modulo 4. This page changes one thing at a time.

## Memory speed, cache and core

The 31 machine codes that branch on a secret, at start address 0 modulo 4. "Appears" counts the codes with no difference while the mode is off and one while it is on, "disappears" the opposite.

| Setting | Time differs, mode off | Time differs, mode on | Appears | Disappears |
| --- | --- | --- | --- | --- |
| Ibex `opentitan`, no extra cycle | 14 | 25 | 14 | 3 |
| Ibex `opentitan`, 1 extra cycle per fetch | 26 | 26 | 2 | 2 |
| Ibex `opentitan`, 2 extra cycles | 23 | 26 | 5 | 2 |
| Ibex `opentitan`, 3 extra cycles | 23 | 26 | 5 | 2 |
| Ibex `opentitan` with a cold cache, no extra cycle | 31 | 28 | 0 | 3 |
| Ibex `opentitan` with a cold cache, 1 extra cycle per fetch | 30 | 26 | 1 | 5 |
| Ibex `opentitan` with a cold cache, 2 extra cycles | 26 | 25 | 5 | 6 |
| Ibex `opentitan` with a cold cache, 3 extra cycles | 27 | 26 | 4 | 5 |
| Ibex `opentitan` with a warm cache, no extra cycle | 14 | 25 | 14 | 3 |
| Ibex `opentitan` with a warm cache, 1 extra cycle per fetch | 14 | 25 | 14 | 3 |
| Ibex `opentitan` with a warm cache, 2 extra cycles | 17 | 23 | 13 | 7 |
| Ibex `opentitan` with a warm cache, 3 extra cycles | 19 | 26 | 12 | 5 |
| CV32E40S, no extra cycle | 14 | 25 | 14 | 3 |
| CV32E40S, 1 extra cycle per fetch | 26 | 23 | 2 | 5 |
| CV32E40S, 2 extra cycles | 25 | 23 | 3 | 5 |
| CV32E40S, 3 extra cycles | 25 | 23 | 3 | 5 |
| CV32E40S without PC hardening, no extra cycle | 26 | 25 | 2 | 3 |
| CV32E40S without PC hardening, 1 extra cycle per fetch | 25 | 23 | 3 | 5 |
| CV32E40S without PC hardening, 2 extra cycles | 25 | 23 | 3 | 5 |
| CV32E40S without PC hardening, 3 extra cycles | 25 | 23 | 3 | 5 |

- **The mode never clears the table.** In every row at least 23 of the 31 codes still differ with the mode on.
- **How often a difference appears depends on the speed of the memory.** With memory that answers at once, a branch over one short instruction costs nothing, and the mode uncovers it. A warm cache looks almost the same to the core. With no extra cycles behind it 45 of the 46 cells below have the same two differences as without a cache, with one extra cycle all 46. With slower memory and no cache most codes already differ with the mode off, because a taken branch then throws away words that are on their way. The mode still changes the size and often the sign.
- **Three codes show no difference in total time** as long as there is no cache and no branch predictor. They are `ct_table_scan` of clang 15.0.6 at `-O1`, `-Os` and `-Oz`. Every secret index executes the same number of instructions of each kind, only in another order. The total is the same, the moment of the odd branch is not. This study compares totals only.
- **A cold cache leaves few codes without a difference.** In the first call between 26 and 31 of the 31 codes differ with the mode off, because two paths load different lines.

## Cores without a mode

The same 46 cells, counted by whether the cycles depend on the secret:

| Core | no extra cycle | 1 extra cycle | 2 extra cycles | 3 extra cycles |
| --- | --- | --- | --- | --- |
| Ibex `small` | 41 | 42 | 37 | 37 |
| Hazard3 without a branch predictor | 22 | 41 | 38 | 38 |
| Hazard3 with a branch predictor, second call | 25 | 41 | 38 | 38 |

On Hazard3 a taken branch costs one cycle more, as on Ibex `opentitan` with the mode off. Without its branch predictor all differences are the same as there, at every memory speed. On Ibex `small` a taken branch costs two cycles more.

## The start address

15 of the 31 codes can begin at an address that is 0 or 2 modulo 4. The linker decides, and a change in another function can move the code. With memory that answers at once, 5 of the 15 have other differences at the other address on Ibex `opentitan`. In 3 of them the time differs at one of the two addresses only while the mode is on. `ct_add128` is one of them. A timing test of one build can pass and the next build fail without a change in this function.

## All cells at a glance

Every cell of the corpus is one code at one start address. The table counts them by two questions. Does the secret change the executed instructions, and does it change the number of cycles? Memory answers at once.

| Core | Path and cycles depend on the secret | Only the path | Only the cycles | Neither |
| --- | --- | --- | --- | --- |
| Ibex `small` | 41 | 5 | 0 | 123 |
| Ibex `opentitan`, mode off | 22 | 24 | 0 | 123 |
| Ibex `opentitan`, mode on | 39 | 7 | 0 | 123 |
| CV32E40S, mode off | 22 | 24 | 0 | 123 |
| CV32E40S, mode on | 39 | 7 | 0 | 123 |
| CV32E40S without PC hardening, mode off | 41 | 5 | 0 | 123 |
| CV32E40S without PC hardening, mode on | 39 | 7 | 0 | 123 |
| Hazard3 without a branch predictor | 22 | 24 | 0 | 123 |

The third column of numbers is zero in every setting that was measured. In this corpus the time never depends on a secret unless the path does.
