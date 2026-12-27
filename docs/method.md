# How a cycle is counted

This page describes the test bench, one run, the programs and what guards the numbers.

## The system

A core sits in a test bench with one memory, which has a port for instructions and one for data ([bench/bench.cpp](../bench/bench.cpp)). Each core has a thin wrapper that gives it the same ports as the others ([rtl/](../rtl)). The cores are translated by Verilator from their published source code at the commits in [config/sources.json](../config/sources.json).

- The port for instructions serves one word at a time and takes 1 + N cycles for it, with N from 0 to 3. With N = 0 the core gets one word per cycle. A fetch starts when the one before it has ended.
- In some settings fetches can overlap. The port then accepts one in every cycle and answers each of them 1 + N cycles later. With N = 0 both are the same.
- The port for data answers in the next cycle, whatever the address is. In some settings it takes one cycle more.
- There are no interrupts, no debugger and no second master on the bus.
- After the last instruction of a function the memory holds zeros. A core fetches ahead, so other words there can change a count, and sometimes a difference. On slower memory the code in front of the call counts, too. Eight codes were tried on Ibex `opentitan` and CV32E40S with a division there in place of a `nop`, and with fetches one by one. In each setting all counts moved by the same number, so no difference changed. If fetches overlap, the code around the call can change a difference: a jump in front of it, or one more instruction between the return and the store that stops the clock. On Hazard3 with its branch predictor, a branch between the calls that jumps back can change a difference at every speed ([tests/test_bench.py](../tests/test_bench.py)).
- Ibex `opentitan` and CV32E40S can insert dummy instructions at random moments. This is switched off, because a call has no single time then. [settings.md](settings.md#random-dummy-instructions) says what happens in the mean. On Ibex the next one comes after a random number of instructions (`security.rst`), so a path that executes more instructions gets more of them on average. CHERIoT, another mode of Ibex `opentitan`, is off as well. The instruction cache of Ibex `opentitan` is on only in the settings with a warm cache.

The results name the cores and their configurations like this:

- `ibex-small`: Ibex, entry `small` of its `ibex_configs.yaml`. It has no mode.
- `ibex-opentitan`: Ibex, entry `opentitan`. The mode is bit 1 of `cpuctrl`, which the register page of Ibex calls `cpuctrlsts`.
- `ibex-opentitan-warm-cache`: `ibex-opentitan` with its instruction cache on and warm, for the corpus only.
- `ibex-opentitan-overlap`: `ibex-opentitan` with fetches that overlap, for the corpus only.
- `ibex-opentitan-slow-data`: `ibex-opentitan` with a data memory that takes one cycle more, for the corpus only.
- `cv32e40s`: CV32E40S with PC hardening and integrity checks, as after reset. It is built without its debug support (the parameter `DEBUG`). PC hardening checks the program counter and the decision of every branch against injected faults. The mode is bit 0 of `cpuctrl`.
- `cv32e40s-unhardened-pc`: the same without PC hardening.
- `hazard3-default`: Hazard3 with `config_default.vh` of its own test bench. It has no mode. An older version of this core is in the chip RP2350 (`csr.adoc`). No chip was measured here.
- `hazard3-parameters`: Hazard3 with the defaults of its parameters, that is without a fast multiplier and without a branch predictor.

CV32E40S has its mode on after reset, and Ibex has it off. Where there is a mode, every run sets it, reads the register back and fails if the core reports another value.

## One run

Every input runs on a fresh model, from reset. A short program ([bench/runner.S](../bench/runner.S), stored as `programs/guest.json`) sets the mode if there is one, loads the arguments and calls the function at least twice, with freshly written buffers each time:

```
    sw    x0, MARK(s0)
    jalr  ra, 0(t1)
    sw    x0, MARK(s0)
```

The clock starts when the memory accepts the first store and stops when it accepts the second one. It is outside the core, so every core is measured the same way. A count includes the call itself, and nothing is subtracted.

The last call is the one that counts, and the last two have to take the same time, or the run fails. There are two calls, and three on Hazard3 with its branch predictor. On that core a short loop can take turns between two times and never settle, but none of the programs here does.

For a warm cache at least 40 more calls come first, in which every path has its turn. By then the cache has cleared itself, which takes 256 cycles after the reset, and holds what this secret and the others have left in it. In this setting two inputs of every path were run, or the only one.

The simulation is exact. The same input always gives the same count, so there are no averages and no statistics, except with [random dummy instructions](settings.md#random-dummy-instructions). A cell differs when any two secrets give different counts. The inputs of a function agree in everything that is public.

## The programs

The corpus is the RV32IMC part of [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu) at version 0.1.1: 17 small functions written without a branch on a secret, built with clang 15.0.6, 17.0.6, 18.1.3 and 23.1.7 at the levels `O1`, `O2`, `O3`, `Os` and `Oz`. That makes 340 builds. The functions were written for that repository after published code. The nine that branch here follow code that a compiler had been seen to break ([sources](sources.md#compilers)). They use no instruction beyond RV32IMC, although Ibex `opentitan` has some for bits and some that save space. With Zba, Zbb, Zbc and Zbs allowed (`rv32imc_zba_zbb_zbc_zbs`), the 82 builds that branch on a secret hold the same machine code, while each of the four compilers changes some of the other builds. Its other extensions were not tried. Each function is called on its own. Inside a loop, or inlined into another function, a compiler can choose other instructions. So the shares in these pages say nothing about how often this happens in a library. [tools/make_corpus.py](../tools/make_corpus.py) builds them again with the same compilers, compares the hash of every object file with the published one, and stores the machine code in [programs/](../programs). Its inputs and its expected outputs are used as well, and eight more inputs for `ct_add128` ([ctcycles/extra_inputs.py](../ctcycles/extra_inputs.py)).

Many builds give the same machine code. The 340 builds hold 98 different ones, and the 82 builds that branch on a secret hold 31. (They are 36 object files, because some differ only in what is not code.) A function can begin at an address that is 0 or 2 modulo 4, and every code was measured at both. This gives 196 cells of a code and a start, 62 of them with a branch on a secret. (An object file of clang 15.0.6 asks the linker for 0, but only the first function in it is sure to begin there. For 2, its functions were compiled into sections of their own, which gives the same code.)

[programs/assembly.json](../programs/assembly.json) holds short programs: single instructions, a sweep over branches, two equal arms, two arms of which one has other registers, a row of the two arms of `ct_add128`, random programs, controls, and one instruction on many operands ([ctcycles/assembly.py](../ctcycles/assembly.py)).

## Paths and secrets

A model of RV32IMC in Python ([ctcycles/isa.py](../ctcycles/isa.py)) runs every program on every input. It knows no cycles. It checks the outputs of the corpus, gives those of the short programs, and marks every value that was computed from a secret. The mark does not follow a branch: what one arm takes from public values is not marked. No branch in the corpus depends on such a value, so those that are not marked go the same way on every path. A path is a sequence of executed instructions together with the direction of every branch.

- For every count in `results/` the core has to retire exactly the instructions of the path that the model expects.
- In the corpus more than one path exists exactly where a branch depends on a secret.
- No address in the corpus is computed from a secret, and none of its programs multiplies or divides.
- A branch on a secret can still choose an address. In 22 of the 31 codes, which are 45 of the 82 builds, the sequence of data addresses depends on the secret. `ct_cmovznz_u64` reads through one of two pointers, for example. Which address it is does not show here, because all aligned ones are equally fast.
- In the corpus every branch on a secret was seen in both directions, except in `ct_table_scan` of clang 15.0.6 at `O2` and `O3`, where 14 branches are each fixed by the one before. There all 16 values of the secret were run.

The last point matters. A test with random values would call `ct_add128` clean. Its rare direction needs a sum of the lower words that has the same upper 32 bits as one of them. For random operands this happens about once in 2^32 calls.

### The difference between two paths

Most codes that branch on a secret have two paths, and the difference is the count of the path on which more branches fall through, minus the count of the other one. Two functions have more paths. In `ct_table_scan` every index of the table has its own. In `ct_frommsg_bits` the path depends on the top bits of four message bytes, and 12 of the 16 patterns were run. Whether their time depends on the secret is decided by all inputs. Where one difference is given for them, index 0 is compared with index 15, and a message of zeros with a message of ones. In three codes of `ct_table_scan` both of these paths fall through equally often. There the difference is the count for index 15 minus the count for index 0. In the main setting (that of the figure in the README) the pair compared has the largest difference of all, except in `ct_table_scan` of clang 15.0.6 at `O2` and `O3`, where it gives 4→5 and the largest is 5→5.

## What guards the numbers

- [tests/](../tests) compare the decoder with LLVM on the code of every program and on all patterns of a compressed instruction, let both benches see wrong outputs, a trap and a missing mode, and repeat a sample from random start values of all registers.
- Two rules predict the counts without seeing them, see [rule.md](rule.md).
- [crosscheck/](../crosscheck) measures and evaluates a second time, with another simulator, another start-up program, another model of the instructions and another evaluation. On Ibex `opentitan` and on CV32E40S it runs the corpus in all 22 settings of [settings.md](settings.md). With memory that answers at once it also runs the programs with a value barrier, the equal arms and the random programs, there with PC hardening only. Every count and every verdict has to be equal. The two ways share the source code of the cores, the programs with their inputs and expected outputs, and three definitions: what a count is, with and without a warm cache, how the memory behaves and what it holds behind a function, and what a difference is, with its two paths, their order and the words for it.
- Not every count has a second way. Where the second simulator does not reach, most have the predictions of [rule.md](rule.md). Some have one way only, for example single divisions and loads at an address that is not aligned.
- [formal/](../formal) proves two statements where a simulation can only try some cases: one about every program on the cores with a mode, see [proof.md](proof.md), and one about all operands of a multiplier, see [promises.md](promises.md). The first one is checked a second way.
- [tools/plant_faults.py](../tools/plant_faults.py) plants one fault at a time, on eight layers from the test bench to the proof, and checks that the check named for it fails, and for the right reason. The answers are in [results/faults.tsv](../results/faults.tsv).
- [tools/check_claims.py](../tools/check_claims.py) looks up the statements of the README, and every number in digits in these pages except [sources.md](sources.md), in its list of claims and tables. Numbers in code, in names, in versions and in units are left out. It fills in most of the measured numbers from the results. [claims.md](claims.md) shows the list with the evidence for each claim.

## Threat model and limits

- **What is secret:** the inputs that carry a key or a message, as the corpus marks them. All other inputs are public, and the same in the runs that are compared.
- **What the observer sees:** one number for each call, its total time, exact to the cycle. This is a weak observer, although it was enough for an attack on a microcontroller ([Van Dijck and others](sources.md#compilers)). The usual rule for constant-time code assumes that the address of every instruction, load and store is seen, and the operands of every instruction whose time varies. By that rule each of the 31 codes fails in both states of the mode ([What constant time means](sources.md#what-constant-time-means)).
- **What is left out:** interrupts, others on the bus, power and injected faults. A simulation of source code says nothing about a finished chip.
- **What a difference means:** the total time depends on the secret. Whether somebody could measure it in a product, and what it would tell, is another question. No attack was tried.
