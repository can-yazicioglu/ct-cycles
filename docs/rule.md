# The rule, and where it comes from

The rule predicts how many cycles a function takes. It knows two things: the executed [path](method.md#paths-and-secrets), and what an instruction costs on the core. The costs come from the manuals and, where these are silent or say something else, from small programs. It does not see the count that it predicts.

## One function, step by step

clang 18.1.3 compiles `ct_sel_and_or`, which selects one of two words with a mask, into five instructions at every level:

```
    andi  a3, a0, 1
    mv    a0, a2
    beqz  a3, 1f
    mv    a0, a1
1:  ret
```

Frank Denis showed the same shape with clang 23 ([sources](sources.md#compilers)). The `andi` takes the secret bit, and `beqz` branches on it. If the bit is 0, the branch is taken and skips one `mv`. If it is 1, the branch falls through and the `mv` runs. On Ibex in its configuration `opentitan`, with memory that answers at once, at start address 0 modulo 4:

| Cycles | bit 0, taken | bit 1, falls through |
| --- | --- | --- |
| Branch, mode off | 2 | 1 |
| Branch, mode on | 3 | 3 |
| Second `mv` | skipped | 1 |
| Whole call, mode off | 9 | 9 |
| Whole call, mode on | 10 | 11 |

The whole call begins with the store that starts the clock (1 cycle) and also holds the call (2), the `andi` and the first `mv` (1 each) and the return (2).

With the mode off, skipping the `mv` saves one cycle, and jumping over it costs one. The two cancel. With the mode on, the branch costs three cycles either way, and what is left is the `mv`. On a core where a taken branch costs two cycles more than one that falls through, the two do not cancel, and the difference shows in both states ([settings.md](settings.md#memory-speed-and-core)).

RV32IMC has no conditional move, so clang can turn a select into a branch over a single move, and one move is exactly what the taken branch costs extra here. For some processors LLVM makes this pair on purpose, because they run it as one operation ([sources](sources.md#ways-out-that-are-not-measured-here)). In 13 of the 14 codes whose difference appears with the mode, every branch on the secret skips exactly one instruction, and in 11 of these it is a move. In the last one, `ct_cmovznz_u64` of clang 15.0.6 at `O2`, three of the four branches skip an `addi` and a jump, and lead to another `addi` that is wide and not aligned. Both ways take 4 cycles there with the mode off. With it on, the one that falls through takes 6 and the other one 5. Of the 14, 7 execute one branch on the secret and end 1 cycle apart. The other 7 execute 4 and end 4 cycles apart.

## The costs

With memory that answers at once and without a branch predictor, every instruction has a fixed cost, and only the path matters. Not covered are division, the upper half of a product, `fence` and system instructions, which the rule refuses, and a load or store at an address that is not aligned. The numbers are cycles, and an arrow leads from the mode off to the mode on.

| Cost of a branch | Taken | Falls through |
| --- | --- | --- |
| Ibex `small` | 3 | 1 |
| Ibex `opentitan` | 2→3 | 1→3 |
| CV32E40S | 3→3 | 2→3 |
| CV32E40S without PC hardening | 3→3 | 1→3 |
| Hazard3 | 2 | 1 |

| Cycles | Ibex `small` | The others |
| --- | --- | --- |
| Arithmetic | 1 | 1 |
| Load | 2 | 1 |
| Next instruction needs the loaded value | 0 | +1 |
| Store | 2 | 1 |
| Jump | 2 | 2 |

Two additions:
- **Alignment.** Where a core fetches anew, it loses one more cycle if the next instruction is 32 bits wide and starts in the middle of a word, because that instruction lies in two words. This concerns jumps and taken branches. With the mode on, it also concerns a branch that falls through, because the core then fetches anew right after it.
- **Jumps to a register.** On CV32E40S a jump such as `ret` waits one cycle longer than other instructions for a register that was computed or loaded just before. With PC hardening a call writes its return address one cycle later, so a function that is only a `ret` may have to wait, too.

A `mul` costs one cycle like other arithmetic, except on Ibex `small` with 3 and on Hazard3 with the defaults of its parameters with 34. A store on Hazard3 waits for its address only.

So this is what switching the mode on does to the difference between two paths. Every branch that falls through on one path and not on the other adds the extra cost of a taken branch to its path, and one more cycle if the instruction after it is wide and not aligned. On Ibex `opentitan` the mode also makes every branch one cycle slower, taken or not. That cancels as long as both paths execute the same number of branches, which is the case for every pair of paths in the corpus. The mode also gives every division its longest time. That comes on top, and no code of the corpus divides. One more case differs, and no program in `programs/` has it: on CV32E40S without PC hardening, a jump that waits right after a branch for a loaded register does not wait with the mode on, so this branch adds one cycle less.

### The rule as a formula

This is for memory that answers at once ([slower memory](#slower-memory) needs more) and for paths without a division. It leaves aside the one case that the paragraph above ends with. Take two paths that execute equally many branches, and call the first one the path on which more of them fall through, or either one if there is no such path. It takes this many cycles longer than the other:

```
mode off    w - k*m
mode on     w + c
```

- `m` is how many more branches fall through on the first path.
- `k` is what a taken branch costs extra with the mode off, 1 on both cores and 2 on CV32E40S without PC hardening.
- `w` is what the rest of the first path takes longer, with the extra cycle wherever a taken branch leads to a wide instruction that is not aligned.
- `c` counts the cycles that the mode adds where a branch falls through to a wide instruction that is not aligned, again the first path minus the other.

So the mode exposes a difference if `w = k*m` and `w + c` is not zero. It hides one if `w + c` is zero and `w` is not `k*m`. With such memory this gives the measured differences of all 31 codes, at both start addresses, on Ibex `opentitan` and on CV32E40S with PC hardening and without. In the 14 exposed codes of the main result (the figure of the README) `w` and `m` are both 1 or both 4. For a single branch without `c` its two halves were known: Dewald and others have the one with the mode off as a rule for AVR, and Pouyanrad and others the one with it on for MSP430. The compilers of GhostRider and SecDivCon pad the two sides so that the first one holds ([sources](sources.md#balanced-branches)).

### Where the costs are documented

- **Ibex**, in `doc/03_reference`. The page `pipeline_details.rst` gives arithmetic, load, store, jump and branch for the two stages of `small`, and the effect of the branch target unit. It says that the third stage of `opentitan` is not described yet, so the costs of its loads and stores were read off small programs. The page `instruction_fetch.rst` says that an instruction across two words takes two fetches, and names the cycle that this costs after a branch for the optional branch predictor only. The source file `ibex_id_stage.sv` says that, with the mode on, every branch takes two cycles in the decode stage.
- **CV32E40S**, in `docs/user_manual/source`. The page `pipeline.rst` gives most of them for both states of the mode and of PC hardening, and under "Hazards" how long a jump waits for the instruction right before it. That it can also wait for a load before that one, and for a call with PC hardening only, was read off small programs. For a jump with PC hardening its table says three cycles. The programs measured here take two. That agrees with `xsecure.rst`, where PC hardening costs an additional cycle only for a branch that is not taken.
- **Hazard3**, in `doc/sections`. The page `instruction_timings.adoc` gives all of them, except the 34 cycles of a `mul`, which were read off a small program.

[ctcycles/rule.py](../ctcycles/rule.py) holds the list. The programs `cost.*` check each entry but the branches. The programs `sweep.*` check those, over 0 to 8 instructions, for every width of the branch, of the skipped instructions and of the target, at both start addresses.

## When the mode hides a branch

With the mode on, a branch costs the same either way, and the core fetches anew after it. What is left is the time of the two sides. So the mode hides a branch whose two sides take equally long. If this holds for every branch on a secret, a code of the corpus is constant-resource, as the literature calls it, and that is less than constant-time ([sources](sources.md#what-constant-time-means)).

**In the corpus the mode pushes one way.** With the mode off, a path never loses by falling through, and mostly gains. The mode takes this gain away. So the path on which more branches fall through gets slower, compared with the other one, or stays as it was. With memory that answers at once the mode adds `c + k*m` to the difference between them, by the two expressions above, and this sum is never negative in the corpus if one of them falls through more often. No two paths in the corpus go the other way, in any of the 22 settings of [settings.md](settings.md#memory-speed-and-core). It is no law. On Ibex taken branches get slower as well, and on slower memory it also counts what the core fetches around them. In the random programs below, the mode moves up to 4 of 746 pairs of paths the other way in one setting. With overlapping fetches on CV32E40S, for which there is no table, this happens in the corpus as well ([settings.md](settings.md#memory-speed-and-core)).

**This can be a coincidence.** The 3 hidden codes are `ct_add128`. One side executes `sltu` and a jump, the other `lw` and `sltu`. While memory answers at once that is 1 + 2 cycles against 1 + 1 + 1, because the `sltu` has to wait one cycle for the loaded value. The `lw` is there only because the two pointers of the function may overlap, so clang loads `y[0]` again after it has stored `x[0]`. With `restrict` pointers clang 18.1.3 leaves the load out, the branch skips a single `sltu`, and in the main setting (that of the figure) the mode exposes it: 0→2 cycles, one for the `sltu` and one because it is wide and not aligned. The coincidence holds at start address 0 modulo 4. There the two sides differ again in every setting measured with slower memory and no cache. At 2 modulo 4 it is the other way round: they differ with fast memory, and a data memory that is one cycle slower makes them equal.

**It is no coincidence if both arms are copies of one another**, down to the registers and the data addresses, with a jump at the end of each. A function has no use for a branch between two copies, so this is a test of the mode and not a way to write one. No code of the corpus has two such arms. Compiled code can come close: K. Komine reports thirty branches that GCC puts into the key generation of a library, and the total number of executed instructions stays the same ([sources](sources.md#compilers)). Arms that differ can take equally long as well, such as those of `ct_add128` above. Those on which lowRISC tests the mode of Ibex differ in one register ([`dit_test`](sources.md#branches-and-the-timing-mode-of-these-cores)). Where the arms stand still matters, because a core fetches words and not instructions. 600 programs try this. They have 30 arms of one to 13 instructions and a jump, among them loads, multiplications and divisions, and place the two copies of an arm at every pair of even addresses modulo 8. For equal addresses there is a second program with the same words after both copies. How often both paths take the same time with the mode on:

| Place of the arms | Ibex | CV32E40S |
| --- | --- | --- |
| **Memory at once** |  |  |
| same modulo 4 | 360/360 | 360/360 |
| others | 104/240 | 104/240 |
| **Slower memory** |  |  |
| same modulo 8, same words after | 360/360 | 360/360 |
| others, same modulo 4 | 694/720 | 716/720 |
| others | 340/720 | 288/720 |

This is Ibex `opentitan` with the cache off and CV32E40S as after reset, on a memory that serves one fetch at a time. CV32E40S without PC hardening gives the same numbers. With the mode off, none of these programs takes the same time on both paths if its arms lie at the same address modulo 4. Slower memory stands for 1, 2 and 3 extra cycles per fetch together.

With slower memory that serves one fetch at a time it also counts what a core fetches ahead. Ibex `opentitan` fetches lines of eight bytes. CV32E40S decides by the number of whole instructions that wait whether it asks for the next word, so there the words after an arm matter as well.

**The arms can also do different things.** In 120 more programs the second arm is the first one with its registers renamed one to one, and with other constants and offsets where it has any. The two begin at the same address modulo 8, and the same words stand after both. With the mode on both paths take the same time in all 120, on both cores and at every speed of the table ([tests/test_bench.py](../tests/test_bench.py)).

Other registers can be enough to break it if they are not renamed one to one. If one arm stores the value that it has just loaded and the other one an older value, only the first one has to wait, and with memory that answers at once it takes one cycle more on both cores. Arms that do the same work in another way are not enough either. In the control, two nops and a jump cost the same while memory answers at once, and not with slower instruction memory that serves one fetch at a time and no cache ([controls](promises.md#controls)). And an equal total is all that the mode gives. The two paths still execute instructions at different addresses, and whoever sees the addresses can tell them apart. The [sources](sources.md#balanced-branches) list more ways to tell balanced arms apart.

## Slower memory

The memory of the test bench serves one fetch at a time, except in the settings where fetches overlap. When a fetch takes longer, the core waits for words, and the list of costs is not enough. [ctcycles/fetch.py](../ctcycles/fetch.py) replays a path cycle by cycle and adds what the source code of each core says about fetching: how many words it keeps, when it asks for the next one, and that a request on the bus cannot be taken back. On CV32E40S it also knows one more wait, after a load into the register that held its address. From two extra cycles per fetch on, every difference in the tables of the corpus is a whole number of fetches, unless fetches overlap or a cache is on.

Hazard3 has an optional branch predictor with one entry. It makes the cost of a branch depend on the past, so the simple rule fails there. The replay knows the predictor and does not fail there.

## How well they predict

How many counts each rule misses, of all that it predicts. The replay covers 0 to 3 extra cycles per fetch, the simple rule and the row on many operands only 0. One count is one path in one setting.

| Programs | Simple rule | Replay |
| --- | --- | --- |
| Corpus | 0/3,280 | 0/14,760 |
| Corpus with value barriers | 0/2,096 | 0/9,432 |
| Other ways to write `ct_add128` | 0/224 | 0/1,008 |
| Two equal arms | 0/8,320 | 0/37,440 |
| Random programs | 0/9,504 | 0/42,768 |
| Single instructions | 0/368 | 0/1,656 |
| The same on many operands | 0/816 | 0/918 |
| Sweep | 0/2,176 | 0/9,792 |
| Controls | 10/190 | 13/848 |

The simple rule does not know the branch predictor of Hazard3, so its column leaves out Hazard3 with its branch predictor. With the predictor it misses 240 of 410 counts of the corpus, and 222 of 2,518 of the four groups named below.

The costs and the replay were completed on the small programs, on the corpus and on other random programs, which are not among those here. No count of the programs with barriers, of the rewritten ones, of the equal arms or of the random programs here was used for them. These four groups are 20,144 counts of the simple rule and 90,648 of the replay, and none is wrong. They are not equally hard. The rules as first committed ([49ad340](https://github.com/can-yazicioglu/ct-cycles/commit/49ad3400aef5262897558d41f034a89b465fbdbf) and [21a4928](https://github.com/can-yazicioglu/ct-cycles/commit/21a4928a1b29d9c3a71bc61f1242e16199b48222)) lacked two waits, that of a jump on CV32E40S for its register and one in how Ibex `opentitan` frees a line buffer. They already get the first three groups right, and miss thousands of counts of the random programs here, which were drawn ([31dcc26](https://github.com/can-yazicioglu/ct-cycles/commit/31dcc265ddafe4cf9815bf47a089ba12849916a2) and [262a6d2](https://github.com/can-yazicioglu/ct-cycles/commit/262a6d2e33d2be908533288f88c76c0b2ccccde6)) after the last correction ([cc385bc](https://github.com/can-yazicioglu/ct-cycles/commit/cc385bcf7ae38c63223741597874b63a6efbb042)). So of the four groups only the random programs show that these two were missing.

The random programs are the hardest test. They are 300 sequences of arithmetic, loads and stores with branches, jumps, calls and loops between them. They come in 27 styles. With up to one extra cycle per fetch, long runs of narrow instructions that often wait for a loaded value let Ibex `opentitan` fetch far ahead. Most of their counts are easy all the same. Some faults in the replay show in a few of the programs only, which is why there are so many. If it lets Ibex `opentitan` use a line buffer again one cycle too early, it is wrong for 4 of the 300, and only with one extra cycle per fetch. `make fresh SEED=7` draws new ones with another seed and tries both rules on them ([tools/fresh_programs.py](../tools/fresh_programs.py)). It needs `clang-18`.

Of the 260 pairs of a barrier program and a start address, 18 have the machine code of a plain build. The corpus already counts them, so they are left out here.

**The only misses in the table** are those of `control.misaligned-load`. It reads a word from an address that may not be aligned. The core then makes two accesses, and the rule does not look at addresses. The manuals of Ibex and CV32E40S name this.

Both rules refuse division and the upper half of a product. Except for `mulhu`, their time depends on the operands on some core here. On CV32E40S a jump right after one of them can also cost less than the list says. Programs with such an instruction are not in the table. Neither rule knows fetches that overlap, slower data memory or a cache.
