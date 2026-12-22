# ct-cycles

[![checks](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml/badge.svg)](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml)

**Constant-time C, a compiler and a RISC-V core with a timing mode. When does the mode hide a branch on a secret, and when does it expose it?**

Compilers sometimes turn constant-time C back into a branch on the secret. [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu) found this in 82 of 340 RV32IMC builds of 17 small functions. Some RISC-V cores have a mode in which a branch costs the same whether it is taken or not. This repository runs the builds on the public source code of such cores and counts every cycle. The 82 with a branch are 31 different machine codes.

**Answer.** On Ibex in its `opentitan` configuration, with the cache off, memory that answers at once and functions that begin on a word boundary, the mode exposes the branch in 14 of the 31 codes and hides it in 3. The 14 codes take the same time for both secrets until the mode is switched on.

The mode does what its manual says: the branch itself costs the same either way. What shows is the instructions that the branch skips. With the mode off, the extra cost of a taken branch can happen to make up for them.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figure-dark.svg">
  <img src="docs/figure-light.svg" width="480" alt="Slope chart with one line for each of 31 machine codes, from its difference in cycles with the mode off to its difference with the mode on. 14 lines start at zero and end at 1 or 4 cycles. 3 lines start at -1 and end at zero. 11 differ in both states and 3 in none.">
</picture>

Each line is one machine code. Its height is the extra time, in cycles, of the path on which the branch falls through. Lines with the same value lie side by side. Codes with more than two paths are compared at two secrets ([docs/method.md](docs/method.md)).

## Why

clang often turns a select into a branch over one move. With the mode off, skipping the move saves one cycle and the taken branch costs one more. Branch plus move, in cycles:

```
               mode off   mode on
taken          2 + 0 = 2  3 + 0 = 3
falls through  1 + 1 = 2  3 + 1 = 4
```

The two paths took the same time by coincidence, and the mode ends the coincidence. Of the 14 codes, 7 execute one such branch and end 1 cycle apart. The other 7 execute 4 of them and end 4 cycles apart.

That a fixed cost per branch cannot hide which instructions run is no surprise. What matters in practice: in this setting a timing test with the mode off passes 17 of the 31 codes, and 14 of these fail once the mode is on. These 14 are 38 of the 82 builds and come from 4 functions.

A rule that knows only the executed instructions and a short list of costs predicts every count of the corpus at this memory speed, as long as there is no cache and no branch predictor. [docs/rule.md](docs/rule.md) has the costs, the limits of the rule and its version for slower memory.

## Other settings

In how many of the 31 codes the time depends on the secret, with the mode off and on:

| Setting | Time differs, off → on | Exposed / hidden |
| --- | --- | --- |
| Ibex, as above | 14 → 25 | 14 / 3 |
| 1 extra cycle per fetch | 26 → 26 | 2 / 2 |
| 3 extra cycles | 23 → 26 | 5 / 2 |
| 1 extra cycle, warm cache | 14 → 25 | 14 / 3 |
| CV32E40S as after reset | 14 → 25 | 14 / 3 |
| CV32E40S without PC hardening | 26 → 25 | 2 / 3 |

The mode never clears the table. It does help where its manual says so: a division by a secret takes 7 to 42 cycles with the mode off and 42 with it on. More settings, start addresses and cores without a mode are in [docs/settings.md](docs/settings.md), the promises of each core in [docs/promises.md](docs/promises.md).

## What removes the difference

The 82 builds with a branch on the secret, in the setting of the figure:

| Repair | Builds that branch | Time differs, off → on |
| --- | --- | --- |
| none | 82 of 82 | 41 → 59 |
| value barrier in the source | 20 of 82 | 20 → 0 |
| `ct_add128` in 32-bit halves | 0 of 20 | 0 → 0 |

A value barrier works where it hides the mask from the compiler, and costs 2 cycles in the median. It does not work in the 20 builds of `ct_add128`, where the compiler itself builds the branch when it splits a 64-bit comparison. Barrier and mode together hide this branch at one start address and not at another. Written as a sum in 32-bit halves, the function needs no comparison and is 4 cycles faster. [docs/repairs.md](docs/repairs.md) has the details.

**For firmware:** treat a branch on a secret as an error in the binary, whatever the core promises. Hide the mask, compare nothing wider than a register, then read the machine code. Use the mode for division, and test in the state in which the product runs.

## How it was checked

- In every run the outputs have to be right, and the core has to execute exactly the instructions that a separate model of RV32IMC expects. Every branch on a secret was seen in both directions where that is possible.
- The rule never sees a count. Its version for slower memory predicts 22,440 counts of the compiled programs. None is wrong.
- A second simulator with a second evaluation, which share no code with the first, give the same count in all 47,976 cases.
- For the sequential multiplier of Hazard3 a proof covers all operands of `mul` and `mulhu`.
- 32 planted faults, on every layer, are each caught by the check named for them.

## Try it

On Ubuntu 24.04, in about a minute and without downloading a compiler:

```
sudo apt-get install git make g++ python3 verilator
git clone https://github.com/can-yazicioglu/ct-cycles
cd ct-cycles
make demo
```

`make check` repeats the tests and compares every number on this page with the results. `make all` measures everything again.

## Limits

- This is a simulation of published source code with an ideal memory. It says nothing about finished chips, power, contention or fault attacks.
- A difference in cycles is not an attack, and nothing was attacked.
- It covers 17 functions, four versions of clang, five levels and total cycles. It makes no statement about current libraries.

## Related work

Deutschmann and others proved that the mode of Ibex makes a branch independent of its operands, and noted that it then allows balanced branches. The manual of CV32E40S lists every cost that the rule needs for that core. Dewald and others and Pouyanrad and others have the balance condition for processors with and without an extra cost for a taken branch. Architectural Mimicry balances code on RISC-V. [docs/sources.md](docs/sources.md) names them all.

## Layout

`bench/`, `rtl/` test bench and wrappers · `ctcycles/` model, rule, evaluation · `programs/`, `repairs/` machine code and sources · `crosscheck/` second way · `formal/` proof · `results/` all tables · [docs/method.md](docs/method.md) how a cycle is counted

## Licence

MIT, see [LICENSE](LICENSE). The cores and the compilers are fetched, not copied, and keep their own licences ([THIRD_PARTY.md](THIRD_PARTY.md)). To cite this repository, use [CITATION.cff](CITATION.cff).
