# ct-cycles

[![checks](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml/badge.svg)](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml)

**Constant-time C, a compiler and a RISC-V core with a mode for data-independent timing. When does the mode hide a branch on a secret, and when does it expose it?**

**Answer.** With the mode on, a branch costs the same, taken or not. What is left is the work behind it. So the mode hides a branch from the total time if both sides take equally long. It exposes one that skips exactly as much work as a taken branch costs extra, because the two cancel only while the mode is off.

On the open core [Ibex](https://github.com/lowRISC/ibex) in its `opentitan` configuration, with the cache off, memory that answers at once and functions on a word boundary, the mode **exposes the branch in 14 of the 31 machine codes** that branch on a secret. Each of the 14 passes a timing test with the mode off and fails it with the mode on. In 3 codes the mode hides the branch. This is no fault of the mode. The manuals promise the same cost for a branch, taken or not, and nothing about the work behind it ([docs/promises.md](docs/promises.md)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figure-dark.svg">
  <img src="docs/figure-light.svg" width="396" alt="Slope chart with one line for each of 31 machine codes, from its difference in cycles with the mode off to its difference with the mode on. 14 lines start at zero and end at 1 or 4 cycles. 3 lines start at -1 and end at zero. 11 differ in both states and 3 in none.">
</picture>

Each line is one machine code. Its height is the extra time, in cycles, of the path on which the branch falls through ([exact definition](docs/method.md#the-difference-between-two-paths)).

## What was measured

Compilers sometimes turn constant-time C back into a branch on the secret. An earlier repository, [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu), found this in 82 of 340 RV32IMC builds of 17 small functions. These 82 builds are 31 different machine codes. In the mode of Ibex (`data_ind_timing`) and [CV32E40S](https://github.com/openhwgroup/cv32e40s) (`dataindtiming`) a branch that falls through costs as much as a taken one. Both cores are simulated here from their public source code.

The 14 exposed codes are 38 builds of 4 functions, and 9 of the 14 belong to `ct_cmovznz_u64`. The 3 hidden ones are all 20 builds of `ct_add128` ([all functions](docs/settings.md#the-functions)). The branch is there in both states. The mode changes what the total time shows of it.

## Why

clang often turns a select into a branch over one move. With the mode off, skipping the move saves one cycle and the taken branch costs one more. Branch plus move, in cycles:

```
mode           off    on
taken          2+0=2  3+0=3
falls through  1+1=2  3+1=4
```

On this core the mode makes a taken branch one cycle slower, too. The two paths take the same time by coincidence, and the mode ends it.

The 3 hidden codes are a coincidence as well ([docs/rule.md](docs/rule.md)). On slower memory without a cache none of them stays hidden. The 2 in the table below are others.

## Other settings

In how many of the 31 codes the time depends on the secret, on Ibex in other settings and on CV32E40S with fast memory:

| Setting | Time differs, off → on | Exposed / hidden |
| --- | --- | --- |
| Ibex, as above | 14 → 25 | 14 / 3 |
| 1 extra cycle per fetch | 26 → 26 | 2 / 2 |
| 1 extra cycle, fetches overlap | 24 → 28 | 4 / 0 |
| 1 extra cycle, warm cache | 14 → 25 | 14 / 3 |
| 1 extra cycle per load and store | 15 → 28 | 13 / 0 |
| CV32E40S with PC hardening | 14 → 25 | 14 / 3 |
| CV32E40S without PC hardening | 26 → 25 | 2 / 3 |

In no setting does the mode bring the number to zero. [docs/settings.md](docs/settings.md) has more settings, and [Hazard3](https://github.com/Wren6991/Hazard3), a core without such a mode.

The mode does help where its manual says so. In the setting of the figure, a call on Ibex that divides by a secret takes 7 or 42 cycles with the mode off and always 42 with it on ([docs/promises.md](docs/promises.md)).

## What removes the difference

The 82 builds with a branch on the secret, in the setting of the figure:

| Repair | Builds that branch | Time differs, off → on |
| --- | --- | --- |
| none | 82 of 82 | 41 → 59 |
| value barrier in the source | 20 of 82 | 20 → 0 |
| `ct_add128` in 32-bit halves | 0 of 20 | 0 → 0 |

A value barrier hides the mask from the compiler. It does not help the 20 builds of `ct_add128`, whose branch comes from a 64-bit comparison. Their 0 with the mode on is the coincidence from above. In 32-bit halves the function needs no such comparison. [docs/repairs.md](docs/repairs.md) has the prices.

**For firmware:** treat a branch on a secret as an error in the binary, whatever the core promises. Hide the mask, compare nothing wider than a register, then read the machine code. Nothing here is a reason to leave the mode off.

## How it was checked

- Every run gives the right output and executes exactly the instructions that a separate model expects.
- A list of costs and a replay of the fetches predict the counts of programs that were not used to complete them: 19,856 with fast memory and 89,352 at every speed. None is wrong. [docs/rule.md](docs/rule.md) says what they do not cover.
- A second simulator and a second evaluation share only the cores, the programs, the inputs and two definitions with the first. All 81,860 counts that were measured both ways are equal ([crosscheck/](crosscheck/README.md)).
- Each of 38 planted faults is caught by the check named for it ([results/faults.tsv](results/faults.tsv)).
- [docs/claims.md](docs/claims.md) names the evidence for every sentence on this page.

## Try it

On Ubuntu 24.04, without a compiler for RISC-V:

```
sudo apt-get update
sudo apt-get install git make g++ python3 verilator
git clone https://github.com/can-yazicioglu/ct-cycles
cd ct-cycles
make demo
```

The demo builds Ibex and measures the codes of the figure again, in one to two minutes. `make check` runs the tests and compares this page with the results (about five minutes). `make verify` measures everything again (about an hour).

## Limits

- This simulates published source code with an ideal memory. It says nothing about finished chips, power, contention or fault attacks.
- A difference in cycles is not an attack, and nothing was attacked. The observer sees only the total time of a call.
- `opentitan` is a configuration of Ibex. No OpenTitan firmware was tested, and OpenTitan's library guards its select against such a branch ([docs/repairs.md](docs/repairs.md)). The random dummy instructions of both cores were off.
- In 22 of the 31 codes the secret also chooses data addresses. All are equally fast here, so this does not show.
- All 31 codes come from nine small functions that follow code known to break, and 16 of them from clang 15.0.6 only. No library was compiled, so these numbers are no rates. GCC was not tried.

## Related work

Agat proposed in 2000 to give both sides of a branch on a secret the same time. Dewald and others and Pouyanrad and others say when two sides are balanced, on processors with and without an extra cost for a taken branch. Deutschmann and others proved for the `small` Ibex that a branch costs the same either way in the mode, and noted that balanced branches then become possible. Schneider and others found branches on secrets in cryptographic libraries, and four functions here follow their examples. Frank Denis showed how clang makes them for RV32. [docs/sources.md](docs/sources.md) names more.

## Layout

`docs/` explanations · `bench/`, `rtl/` test bench · `ctcycles/` model, rules, evaluation · `programs/` machine code · `repairs/` `ct_add128` written in three other ways · `crosscheck/` second simulator · `formal/` proof for a multiplier of Hazard3 · `tests/`, `tools/` checks, demo · `config/` pinned sources · `results/` [tables](results/README.md)

## Licence

MIT ([LICENSE](LICENSE)). The cores and compilers are downloaded and keep their own licences ([THIRD_PARTY.md](THIRD_PARTY.md)). To cite: [CITATION.cff](CITATION.cff).
