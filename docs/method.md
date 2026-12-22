# How a cycle is counted

This page describes the test bench, one run, the programs and what guards the numbers.

## The system

A core sits in a test bench with one memory for instructions and one for data ([bench/bench.cpp](../bench/bench.cpp)). Each core has a thin wrapper that gives it the same ports as the others ([rtl/](../rtl)). The cores are translated by Verilator from their published source code at the commits in [config/sources.json](../config/sources.json).

- The instruction memory serves one word at a time and takes 1 + N cycles for it, with N from 0 to 3. With N = 0 the core gets one word per cycle.
- The data memory always answers in the next cycle.
- There are no interrupts, no debugger and no second master on the bus.

The results name the cores and their configurations like this:

- `ibex-small`: Ibex, entry `small` of its `ibex_configs.yaml`. It has no mode.
- `ibex-opentitan`: Ibex, entry `opentitan`, with the instruction cache off. The mode is bit 1 of `cpuctrl`.
- `ibex-opentitan-cache`: the same with the instruction cache on.
- `cv32e40s`: CV32E40S with PC hardening and integrity checks, as after reset. The mode is bit 0 of `cpuctrl`.
- `cv32e40s-unhardened-pc`: the same without PC hardening.
- `hazard3-default`: Hazard3 with `config_default.vh` of its own test bench. It has no mode.
- `hazard3-parameters`: Hazard3 with the defaults of its parameters, that is without a fast multiplier and without a branch predictor.

CV32E40S has its mode on after reset. Here every run sets the mode, reads the register back and fails if the core reports another value.

## One run

Every input runs on a fresh model, from reset. A short program ([bench/runner.S](../bench/runner.S)) sets the mode, loads the arguments and calls the function twice, with freshly written buffers each time:

```
    sw    x0, MARK(s0)
    jalr  ra, 0(t1)
    sw    x0, MARK(s0)
```

The clock starts when the memory accepts the first store and stops when it accepts the second one. It is outside the core, so every core is measured the same way. A count includes the call itself, and nothing is subtracted. The second call is the one that counts. On cores without a cache and without a branch predictor both calls have to take the same time, or the run fails.

The simulation is exact. The same input always gives the same count, so there are no averages and no statistics. A cell differs when two secrets give different counts. The inputs of a function agree in everything that is public.

## The programs

The corpus is the RV32IMC part of [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu) at version 0.1.1: 17 small functions written without a branch on a secret, built with clang 15.0.6, 17.0.6, 18.1.3 and 23.1.7 at `-O1`, `-O2`, `-O3`, `-Os` and `-Oz`. That makes 340 builds. [tools/make_corpus.py](../tools/make_corpus.py) builds them again with the same compilers, compares the hash of every object file with the published one, and stores the machine code in [programs/](../programs). Its inputs and its expected outputs are used as well.

Many builds give the same machine code. The 340 builds hold 98 different ones, and the 82 builds that branch on a secret hold 31. (They are 36 object files, because some differ only in what is not code.) A code can begin at an address that is 0 or 2 modulo 4. Code from clang 15.0.6 asks for 0. This gives 169 cells of a code and a start, 46 of them with a branch on a secret.

[programs/assembly.json](../programs/assembly.json) holds programs of a few lines: single instructions, a sweep over branches, controls, and one instruction on many operands ([ctcycles/assembly.py](../ctcycles/assembly.py)).

## Paths and secrets

A model of RV32IMC in Python ([ctcycles/isa.py](../ctcycles/isa.py)) runs every program on every input. It knows no cycles. It checks the outputs and marks every value that was computed from a secret. A path is a sequence of executed instructions together with the direction of every branch.

- In every run the core has to retire exactly the instructions of the path that the model expects.
- More than one path exists exactly where a branch depends on a secret.
- No address, no multiplication and no division in the corpus depends on a secret.
- Every branch on a secret was seen in both directions. The exception is `ct_table_scan` of clang 15.0.6 at `-O2`, where an earlier branch already fixes the outcome of 14 later ones. There all 16 values of the secret were run.

The last point matters. A test with random values would call `ct_add128` clean, because its rare direction needs an upper half that is zero.

Most codes have two paths, and the difference is the count of the path on which more of these branches fall through, minus the count of the other one. Two functions have more paths, one for every index of a table or every pattern of message bits. There index 0 is compared with index 15, and a message of zeros with a message of ones.

## What guards the numbers

- [tests/](../tests) compare the decoder with LLVM on every program and on all 16-bit patterns, let the bench see wrong outputs, a trap and a missing mode, and repeat a sample from random start values of all registers.
- Two rules predict the counts without seeing them, see [rule.md](rule.md).
- [crosscheck/](../crosscheck) measures and evaluates the corpus a second time, with another simulator, another start-up program, another model of the instructions and another evaluation. It shares no code with the rest. Its results have to be equal in every count and every verdict.
- [formal/](../formal) proves a statement about all operands where a simulation can only try some, see [promises.md](promises.md).
- [tools/plant_faults.py](../tools/plant_faults.py) plants one fault at a time, on every layer, and checks that the check named for it fails, and for the right reason. The answers stand in [results/faults.tsv](../results/faults.tsv).
- [tools/check_claims.py](../tools/check_claims.py) compares every number in the README and in these pages with the results. [claims.md](claims.md) is its list.
