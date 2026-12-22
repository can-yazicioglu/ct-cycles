# The rule, and where it comes from

The rule predicts how many cycles a function takes. It knows two things: which instructions were executed, and what an instruction costs on the core. It never sees a measured count.

## One function, step by step

clang 18.1.3 compiles `ct_sel_and_or`, which selects one of two words with a mask, into five instructions at every level:

```
    andi  a3, a0, 1
    mv    a0, a2
    beqz  a3, 1f
    mv    a0, a1
1:  ret
```

The `andi` takes the secret bit, and `beqz` branches on it. If the bit is 0, the branch is taken and skips one `mv`. If it is 1, the branch falls through and the `mv` runs. On Ibex in its configuration `opentitan`, with memory that answers at once:

| Cycles | bit 0, taken | bit 1, falls through |
| --- | --- | --- |
| Branch, mode off | 2 | 1 |
| Branch, mode on | 3 | 3 |
| Second `mv` | skipped | 1 |
| Whole call, mode off | 9 | 9 |
| Whole call, mode on | 10 | 11 |

With the mode off, skipping the `mv` saves one cycle, and jumping over it costs one. The two cancel. With the mode on the branch costs three cycles either way, and what is left is the `mv`.

clang makes this shape often. RV32IMC has no conditional move, so the compiler turns a select into a branch over a single move, and one move is exactly what a taken branch costs extra on this core. In 13 of the 14 codes whose difference appears with the mode, every branch on the secret skips exactly one instruction, and in 11 of these it is a move.

## The costs

With memory that answers at once, every instruction has a fixed cost, except division and the upper half of a product. Only the sequence of instructions matters. The numbers are cycles, and an arrow leads from the mode off to the mode on.

| Cost of a branch | Taken | Falls through |
| --- | --- | --- |
| Ibex `small` | 3 | 1 |
| Ibex `opentitan` | 2 → 3 | 1 → 3 |
| CV32E40S | 3 → 3 | 2 → 3 |
| CV32E40S without PC hardening | 3 → 3 | 1 → 3 |
| Hazard3 | 2 | 1 |

| Cycles | Ibex `small` | The others |
| --- | --- | --- |
| Arithmetic | 1 | 1 |
| Load | 2 | 1 |
| Next instruction needs the loaded value | 0 | +1 |
| Store | 2 | 1 |
| Jump | 2 | 2 |

Two additions:
- **Alignment.** Where a core fetches anew, it loses one more cycle if the next instruction is 32 bits wide and starts in the middle of a word, because that instruction lies in two words. This concerns jumps and taken branches. With the mode on it also concerns a branch that falls through, because the core then fetches anew right behind it.
- **Jumps to a register.** On CV32E40S a jump such as `ret` waits one cycle longer than other instructions for a register that was written just before. With PC hardening a call writes its return address one cycle later, so a function that only returns has to wait, too.

A `mul` costs one cycle like other arithmetic, except on Ibex `small` with 3 and on Hazard3 without its fast multiplier with 34. A store on Hazard3 does not wait for the loaded value that it stores.

So switching the mode on changes the difference between two paths in one way only. Every branch that falls through on one path and not on the other adds the extra cost of a taken branch, and one more cycle if the instruction behind it is wide and not aligned. On Ibex `opentitan` the mode also makes every branch one cycle slower, taken or not. That cancels as long as both paths execute the same number of branches, which is the case for every pair of paths in the corpus.

**Where the costs are documented**
- Ibex, `doc/03_reference/pipeline_details.rst`: arithmetic, load, store, jump and branch for the two-stage pipeline of `small`, and the effect of the branch target unit. The manual says that the third stage of `opentitan` is not described yet, so the costs of its loads and stores were read off small programs. That every branch takes two cycles in the decode stage with the mode on stands in `rtl/ibex_id_stage.sv`. That an instruction across two words takes two fetches stands in `doc/03_reference/instruction_fetch.rst`. The page names the cycle that this costs behind a branch for the optional branch predictor only.
- CV32E40S, `docs/user_manual/source/pipeline.rst`: all of them, with the mode off and on and with PC hardening off and on, and under "Hazards" how long a jump waits for its register. For a jump with PC hardening its table says three cycles. The programs measured here take two. That agrees with `xsecure.rst`, where PC hardening costs an additional cycle only for a branch that is not taken.
- Hazard3, `doc/sections/instruction_timings.adoc`: all of them, except the 34 cycles of a `mul` without its fast multiplier, which were read off a small program.

[ctcycles/rule.py](../ctcycles/rule.py) holds the list. The programs `cost.*` check each entry, and the programs `sweep.*` check branches over 0 to 8 instructions in every mix of widths and alignments.

## Slower memory

When a fetch takes longer, the core waits for words, and the list of costs is not enough. [ctcycles/fetch.py](../ctcycles/fetch.py) replays a path cycle by cycle and adds what the source code of each core says about fetching: how many words it keeps, when it asks for the next one, and that a request on the bus cannot be taken back. From two extra cycles per fetch on, every difference in the corpus is a whole number of fetches, as long as there is no cache. The time then counts fetched words, not instructions.

Hazard3 has an optional branch predictor with one entry. It makes the cost of a branch depend on the past, so the simple rule fails there. The replay knows the predictor and does not.

## How well they predict

How many counts each rule misses, of all that it predicts. The simple rule is used for memory that answers at once, the replay for 0 to 3 extra cycles per fetch. One count is one path in one setting. A core that remembers the past gives two, one for each call.

| Programs | Simple rule | Replay |
| --- | --- | --- |
| Corpus | 0 of 2,328 | 0 of 11,640 |
| Corpus with value barriers | 0 of 1,968 | 0 of 9,840 |
| Other ways to write `ct_add128` | 0 of 192 | 0 of 960 |
| Single instructions | 0 of 368 | 0 of 1,840 |
| Sweep | 0 of 2,176 | 0 of 10,880 |
| Controls | 10 of 190 | 13 of 936 |

The simple rule is counted here without the branch predictor of Hazard3. With it, 302 of 582 counts of the corpus are wrong.

The costs and the replay were completed on the small programs and on the corpus. The programs with barriers and the rewritten ones were predicted afterwards, without a change. Of the 229 pairs of a barrier program and a start address, 213 hold machine code that the corpus does not have.

**The only misses** are those of `control.misaligned-load`. It reads a word from an address that may not be aligned. The core then makes two accesses, and the rule does not look at addresses. The manuals of Ibex and CV32E40S name this.

Both rules refuse division and the upper half of a product, because their time can depend on the operands. Programs with such an instruction are not in the table. Neither rule knows the instruction cache.
