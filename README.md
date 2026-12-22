# ct-cycles

[![checks](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml/badge.svg)](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml)

**Constant-time C, a compiler and a RISC-V core with a timing mode. When does the mode hide a branch on a secret, and when does it expose it?**

Compilers sometimes turn constant-time C back into a branch on the secret. [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu) found this in 82 of 340 RV32IMC builds of 17 small functions. Some RISC-V cores have a mode for data-independent timing, in which a branch that falls through costs as much as a taken one. This repository simulates such cores from their public source code and counts cycles. The observer sees only the total time of a call.

**Answer.** The mode hides a branch between two equal arms. It exposes a branch that skips exactly as much work as a taken branch costs extra. The 82 builds are 31 different machine codes. On Ibex in its `opentitan` configuration, with the cache off, memory that answers at once and functions that begin on a word boundary, the mode exposes the branch in 14 of the 31 codes and hides it in 3. The 14 codes take the same time for both secrets until the mode is switched on.

The mode does what its manual says. The branch is there in both states, and the mode only changes whether the total time shows it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figure-dark.svg">
  <img src="docs/figure-light.svg" width="480" alt="Slope chart with one line for each of 31 machine codes, from its difference in cycles with the mode off to its difference with the mode on. 14 lines start at zero and end at 1 or 4 cycles. 3 lines start at -1 and end at zero. 11 differ in both states and 3 in none.">
</picture>

Each line is one machine code. Its height is the extra time, in cycles, of the path on which the branch falls through. Lines with the same two values lie side by side. Codes with more than two paths are compared at two secrets ([docs/method.md](docs/method.md)).

## Why

clang often turns a select into a branch over one move. With the mode off, skipping the move saves one cycle and the taken branch costs one more. Branch plus move, in cycles:

```
               mode off   mode on
taken          2 + 0 = 2  3 + 0 = 3
falls through  1 + 1 = 2  3 + 1 = 4
```

The two paths took the same time by coincidence, and the mode ends the coincidence. Of the 14 codes, 7 execute one such branch and end 1 cycle apart. The other 7 execute 4 and end 4 cycles apart.

That a fixed cost per branch cannot hide which instructions run is no surprise. But a timing test with the mode off passes 17 of the 31 codes, and 14 of these fail once the mode is on. These 14 are 38 of the 82 builds, from 4 functions. The 3 hidden codes are the 20 builds of `ct_add128`, and with slower memory the mode hides none of them.

Equal arms do stay hidden. With the same instructions at the same address modulo 4, both paths took the same time in all 768 cases with the mode on, and in none with it off.

## Other settings

In how many of the 31 codes the time depends on the secret:

| Setting | Time differs, off → on | Exposed / hidden |
| --- | --- | --- |
| Ibex, as above | 14 → 25 | 14 / 3 |
| 1 extra cycle per fetch | 26 → 26 | 2 / 2 |
| 3 extra cycles | 23 → 26 | 5 / 2 |
| 1 extra cycle, warm cache | 14 → 25 | 14 / 3 |
| CV32E40S with PC hardening | 14 → 25 | 14 / 3 |
| CV32E40S without PC hardening | 26 → 25 | 2 / 3 |

In no setting does the mode bring the number to zero. It does help where its manual says so: on Ibex a call that divides by a secret takes 7 or 42 cycles with the mode off and always 42 with it on ([docs/promises.md](docs/promises.md)). [docs/settings.md](docs/settings.md) has more settings.

## What removes the difference

The 82 builds with a branch on the secret, in the setting of the figure:

| Repair | Builds that branch | Time differs, off → on |
| --- | --- | --- |
| none | 82 of 82 | 41 → 59 |
| value barrier in the source | 20 of 82 | 20 → 0 |
| `ct_add128` in 32-bit halves | 0 of 20 | 0 → 0 |

A value barrier hides the mask from the compiler, for 2 cycles in the median. It does not help `ct_add128`, where the compiler makes the branch when it splits a 64-bit comparison. There the mode helps only at one start address and with fast memory. Added in 32-bit halves, the function needs no comparison and is 4 cycles faster ([docs/repairs.md](docs/repairs.md)).

**For firmware:** treat a branch on a secret as an error in the binary, whatever the core promises. Hide the mask, compare nothing wider than a register, then read the machine code. Use the mode for division, and test in the state in which the product runs.

## How it was checked

- Every run has to give the right output and to execute exactly the instructions that a separate model expects.
- A rule that knows only the executed instructions and a few costs predicts 52,800 counts of programs that played no part in making it. None is wrong ([docs/rule.md](docs/rule.md)).
- A second simulator and a second evaluation, which share no code with the first, repeat Ibex `opentitan` and CV32E40S in the setting of the figure. All 52,648 counts are equal.
- For the sequential multiplier of Hazard3, a third core, a proof covers all operands of `mul` and `mulhu`.
- 34 planted faults, on every layer, are each caught by the check named for them.

## Try it

On Ubuntu 24.04, without a compiler for RISC-V:

```
sudo apt-get install git make g++ python3 verilator
git clone https://github.com/can-yazicioglu/ct-cycles
cd ct-cycles
make demo
```

The demo takes one to two minutes. `make check` runs the tests and compares the numbers on this page with the results (about five minutes). `make verify` measures everything again (about an hour).

## Limits

- This is a simulation of published source code with an ideal memory that serves one fetch at a time. It says nothing about finished chips, power, contention or fault attacks.
- A difference in cycles is not an attack, and nothing was attacked.
- In 22 of the 31 codes the secret also chooses data addresses. Here all addresses are equally fast, so this does not show.
- It covers 17 functions, four versions of clang, five levels and total cycles. It makes no statement about current libraries.

## Related work

Deutschmann and others proved that the mode of Ibex makes a branch independent of its operands, and noted that it then allows balanced branches. The manual of CV32E40S lists every cost that the rule needs for that core. Dewald and others and Pouyanrad and others have the balance condition for processors with and without an extra cost for a taken branch. Architectural Mimicry balances code on RISC-V. [docs/sources.md](docs/sources.md) names them all.

## Layout

`bench/`, `rtl/` test bench and wrappers · `ctcycles/` model, rule, evaluation · `programs/`, `repairs/` machine code and sources · `crosscheck/` second way · `formal/` proof · `results/` all tables · [docs/method.md](docs/method.md) how a cycle is counted

## Licence

MIT, see [LICENSE](LICENSE). The cores and the compilers are fetched, not copied, and keep their own licences ([THIRD_PARTY.md](THIRD_PARTY.md)). To cite this repository, use [CITATION.cff](CITATION.cff).
