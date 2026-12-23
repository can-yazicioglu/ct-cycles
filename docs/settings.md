# How stable are the answers?

The main result holds for one setting: Ibex `opentitan`, instruction cache off, memory without extra cycles, code at an address that is 0 modulo 4. This page changes one thing at a time.

## Memory speed, cache and core

The instruction memory takes 0 to 3 extra cycles for a fetch, as the first column says. All functions begin at 0 modulo 4. A field such as 14→25 (14/3) holds four numbers. The time depends on the secret in 14 of the 31 machine codes with the mode off and in 25 with it on. The mode exposes this in 14 codes and hides it in 3.

**Ibex `opentitan` without its cache.** The memory serves the fetches one by one, or it accepts one in every cycle and answers each of them that much later, so that they overlap. In the last column it serves them one by one, and every load and store takes one cycle more as well.

| Extra | One by one | Overlap | Slower data |
| --- | --- | --- | --- |
| 0 | 14→25 (14/3) | 14→25 (14/3) | 15→28 (13/0) |
| 1 | 26→26 (2/2) | 24→28 (4/0) | 27→27 (1/1) |
| 2 | 23→26 (5/2) | 28→28 (0/0) | 26→26 (2/2) |
| 3 | 23→26 (5/2) | 28→28 (0/0) | 26→26 (2/2) |

**Ibex `opentitan` with a warm cache, and CV32E40S**, which has no cache. The memory serves one fetch at a time. The cache is warm because the function was called before, with this secret and with others in turn.

| Extra | Ibex, warm cache | CV32E40S with PC hardening | CV32E40S without |
| --- | --- | --- | --- |
| 0 | 14→25 (14/3) | 14→25 (14/3) | 26→25 (2/3) |
| 1 | 14→25 (14/3) | 26→23 (2/5) | 25→23 (3/5) |
| 2 | 14→25 (14/3) | 25→23 (3/5) | 25→23 (3/5) |
| 3 | 16→25 (14/5) | 25→23 (3/5) | 25→23 (3/5) |

- **In no setting does the mode bring the number to zero.** At least 23 of the 31 codes differ with the mode on in every field.
- **The hidden codes do not stay hidden.** The mode hides 3 codes in the main setting, all of them `ct_add128`. Without the cache, it hides none of these on any slower memory in the table. The 2 codes that Ibex hides with one fetch at a time are others.
- **How often a difference appears depends on the speed of the memory.** With memory that answers at once, a branch over one short instruction makes no difference on Ibex `opentitan` and on CV32E40S with PC hardening, and the mode uncovers it. A warm cache does the same. With up to two extra cycles per fetch, all 582 counts of the corpus with a warm cache are those of fast memory without a cache. With three it is 550. With slower memory and no cache most codes already differ with the mode off, because a taken branch then throws away words that are on their way. The mode still changes the size and often the sign.
- **Slower data memory ends the hiding of `ct_add128`, not the exposing.** If only loads and stores take one cycle more, the mode exposes 13 codes and hides none. One side of `ct_add128` has one load more than the other. CV32E40S, the repairs and the equal arms were not measured this way.
- **If fetches overlap, the coincidences end sooner.** Ibex can ask for the next words while others are on their way. On a slower memory that allows this, the mode exposes 4 codes with one extra cycle and none with two or three, and it hides none. On CV32E40S there is no single count to give, because the time of a call then depends on the call before it.
- **Three codes show no difference in total time** as long as there is no cache and no branch predictor. They are `ct_table_scan` of clang 15.0.6 at `-O1`, `-Os` and `-Oz`. Every secret index executes the same number of instructions of each kind, only in another order. The total is the same. The moment of the odd branch and the address that is read are not. This study compares totals only.
- **A cold cache was not measured.** The first call of a function can take longer than the later ones.

## Cores without a mode

A cell is one code at one start address. In how many of the 46 cells that branch on a secret the time depends on it:

| Extra cycles per fetch | 0 | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| Ibex `small` | 41 | 42 | 37 | 37 |
| Hazard3 without a branch predictor | 22 | 41 | 38 | 38 |
| Hazard3 with a branch predictor | 25 | 41 | 38 | 38 |

On Hazard3 a taken branch costs one cycle more, as on Ibex `opentitan` with the mode off. Without its branch predictor all differences are the same as there, at every memory speed. With it, the count is that of the third call with the same secret. On Ibex `small` a taken branch costs two cycles more.

## The start address

15 of the 31 codes can begin at an address that is 0 or 2 modulo 4. The linker decides, and a change in another function can move the code. With memory that answers at once, 5 of the 15 have other differences at the other address on Ibex `opentitan`. With the mode on, 3 of them differ at only one of the two addresses. Two of these are `ct_add128`. So a timing test of one build can pass and the next build fail without a change in this function. On a microcontroller with a cache, such a test can also report a difference that comes only from the code around the call ([sources](sources.md#what-constant-time-means)).

If all 15 begin at 2 modulo 4, the mode exposes 13 of the 31 codes and hides 2.

## The functions

Nine of the 17 functions branch on a secret in at least one of their 20 builds. The main setting again, for each of them:

| Function | Builds that branch | Codes | Exposed / hidden |
| --- | --- | --- | --- |
| `ct_cmovznz_u64` | 20 | 15 | 9 / 0 |
| `ct_add128` | 20 | 3 | 0 / 3 |
| `ct_sel_and_or` | 15 | 3 | 3 / 0 |
| `ct_table_scan` | 5 | 4 | 0 / 0 |
| `ct_csubq` | 5 | 1 | 0 / 0 |
| `ct_decompose_wrap` | 5 | 1 | 1 / 0 |
| `ct_ghash_halve` | 5 | 1 | 0 / 0 |
| `ct_xts_double` | 5 | 1 | 1 / 0 |
| `ct_frommsg_bits` | 2 | 2 | 0 / 0 |

- `ct_cmovznz_u64` copies one of two numbers of four 64-bit words.
- `ct_add128` adds two 128-bit numbers.
- `ct_sel_and_or` selects one of two words with a mask.
- `ct_table_scan` reads one word of a table by reading all of them.
- `ct_csubq` subtracts a constant if the result is not negative.
- `ct_decompose_wrap` turns one value into zero and leaves the others.
- `ct_ghash_halve` and `ct_xts_double` shift a 128-bit number by one bit and work the lost bit back in.
- `ct_frommsg_bits` turns every bit of a message into zero or a constant.

The other eight have no branch on a secret in any build: `ct_sel_xor`, `ct_cswap`, `ct_cmov_buf`, `ct_eq`, `ct_lt_mask`, `ct_is_zero_mask`, `ct_verify` and `ct_minmax`. [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu) has the C code of all.

## The compiler

The main setting again, for each version of clang on its own. A code that two versions make is counted for both.

| clang | Codes that branch | Exposed / hidden |
| --- | --- | --- |
| 15.0.6 | 16 | 6 / 1 |
| 17.0.6 | 6 | 3 / 1 |
| 18.1.3 | 7 | 4 / 1 |
| 23.1.7 | 7 | 4 / 1 |

The oldest version makes 16 of the 31 codes, and no other version makes any of these. It branches in 9 of the 17 functions. The newer ones do so in 2 or 3: `ct_cmovznz_u64` and `ct_add128`, and with 18.1.3 and 23.1.7 also `ct_sel_and_or`.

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
