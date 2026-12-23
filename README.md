# ct-cycles

[![checks](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml/badge.svg)](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml)

**Constant-time C, a compiler and a RISC-V core with a timing mode. When does the mode hide a branch on a secret, and when does it expose it?**

**Answer.** With the mode on, a branch costs the same, taken or not. What is left is the work behind it. So the mode hides a branch from the total time if both sides take equally long. It exposes one that skips exactly as much work as a taken branch costs extra, because the two cancel only while the mode is off.

On the open core [Ibex](https://github.com/lowRISC/ibex) in its `opentitan` configuration, with the cache off, memory that answers at once and functions on a word boundary, the mode **exposes the branch in 14 of 31 machine codes** and hides it in 3. This is no fault of the mode. The manuals promise the same cost for a branch, taken or not, and nothing about the work behind it ([docs/promises.md](docs/promises.md)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figure-dark.svg">
  <img src="docs/figure-light.svg" width="396" alt="Slope chart with one line for each of 31 machine codes, from its difference in cycles with the mode off to its difference with the mode on. 14 lines start at zero and end at 1 or 4 cycles. 3 lines start at -1 and end at zero. 11 differ in both states and 3 in none.">
</picture>

Each line is one machine code. Its height is the extra time, in cycles, of the path on which the branch falls through ([exact definition](docs/method.md#paths-and-secrets)).

## What was measured

Compilers sometimes turn constant-time C back into a branch on the secret. An earlier repository, [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu), found this in 82 of 340 RV32IMC builds of 17 small functions. These 82 builds are 31 different machine codes. Ibex and [CV32E40S](https://github.com/openhwgroup/cv32e40s) have a mode for data-independent timing (`data_ind_timing`, `dataindtiming`), in which a branch that falls through costs as much as a taken one. This repository simulates both cores from their public source code and counts cycles.

The 14 exposed codes are 38 builds of 4 functions, and the 3 hidden ones are 20 builds of one function. Another 11 codes differ in both states, and 3 in neither. The branch is there in both states. The mode only changes whether the total time shows it.

## Why

clang often turns a select into a branch over one move. With the mode off, skipping the move saves one cycle and the taken branch costs one more. Branch plus move, in cycles:

```
mode           off    on
taken          2+0=2  3+0=3
falls through  1+1=2  3+1=4
```

The two paths take the same time by coincidence, and the mode ends it. The 3 hidden codes are a coincidence as well. Without the cache, none stays hidden on the slower memories ([docs/rule.md](docs/rule.md)).

That a fixed cost per branch cannot hide which instructions run is no surprise. But a timing test with the mode off passes 17 of the 31 codes, and 14 of these fail once the mode is on.

## Other settings

In how many of the 31 codes the time depends on the secret:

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

The mode does help where its manual says so. On Ibex, as in the figure, a call that divides by a secret takes 7 or 42 cycles with the mode off and always 42 with it on ([docs/promises.md](docs/promises.md)).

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
- Two rules predict the counts of programs that were not used to complete them, 19,856 for fast memory and 99,280 for every speed. None is wrong. [docs/rule.md](docs/rule.md) says what they do not cover.
- A second simulator and a second evaluation share no code with the first. All 64,704 counts that were measured both ways are equal ([crosscheck/](crosscheck/README.md)).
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

The demo downloads Ibex, builds it and measures the codes of the figure again, in one to two minutes. `make check` runs the tests and compares the numbers on this page with the results (about five minutes). `make verify` measures everything again (about an hour).

## Limits

- This simulates published source code with an ideal memory. It says nothing about finished chips, power, contention or fault attacks.
- A difference in cycles is not an attack, and nothing was attacked. The observer sees only the total time of a call.
- `opentitan` is a configuration of Ibex. No OpenTitan firmware was tested, and the random dummy instructions of both cores were off.
- In 22 of the 31 codes the secret also chooses data addresses. All addresses are equally fast here, so this does not show.
- The 17 functions were written after published code, and each is called on its own. No library was compiled, so these numbers are no rates. GCC was not tried.

## Related work

Agat proposed in 2000 to give both sides of a branch on a secret the same time. Dewald and others and Pouyanrad and others have the condition for processors with and without an extra cost for a taken branch. Deutschmann and others proved for the `small` Ibex that a branch costs the same either way in the mode, and noted that balanced branches then become possible. Schneider and others found branches on secrets in cryptographic libraries, and four functions here follow their examples. Frank Denis showed how clang makes them for RV32. [docs/sources.md](docs/sources.md) names more.

## Layout

`docs/` explanations · `bench/`, `rtl/` test bench · `ctcycles/` model, rules, evaluation · `programs/`, `repairs/` machine code, sources · `crosscheck/` second simulator · `formal/` proof for a multiplier of Hazard3 · `tests/`, `tools/` checks, demo · `config/` pinned sources · `results/` [tables](results/README.md)

## Licence

MIT ([LICENSE](LICENSE)). The cores and compilers are downloaded and keep their own licences ([THIRD_PARTY.md](THIRD_PARTY.md)). To cite: [CITATION.cff](CITATION.cff).
