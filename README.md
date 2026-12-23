# ct-cycles

[![checks](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml/badge.svg)](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml)

**Constant-time C, compiled by clang for a RISC-V core with a mode for data-independent timing: when does the mode hide a branch on a secret, and when does it expose it?**

**Answer.** clang put a branch on a secret into 31 different compiled versions of nine small functions. On the open core [Ibex](https://github.com/lowRISC/ibex) in its `opentitan` configuration, the mode **exposes the branch in 14 of these 31**: the total time of a call depends on the secret only once the mode is on. In 3 it is the other way round, and the mode hides the branch. In 11 the time depends on the secret in both states, and in 3 in neither.

This is a simulation with the cache off, memory that answers at once and functions on a word boundary. With slower instruction memory most of the 31 differ in both states, and the mode exposes 0 to 5 and hides 0 to 2. A warm cache can bring the first numbers back ([other settings](#other-settings)).

**When and why.** On this core a branch costs one cycle less if it is not taken. The mode removes this advantage, so the path on which the branch falls through gets slower, compared with the other path. If both took the same time before, the branch is now exposed. If that path was ahead by exactly the lost advantage, the branch is now hidden ([exact rule](docs/rule.md#the-costs)). None of this is a fault of the mode, or a reason to leave it off. The manual promises the same cost for a branch, taken or not, and nothing about the code after it ([docs/promises.md](docs/promises.md)). What helps stands [below](#what-removes-the-difference).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figure-dark.svg">
  <img src="docs/figure-light.svg" width="340" alt="Slope chart with one line for each of 31 machine codes, from its difference in cycles with the mode off to its difference with the mode on. 14 lines start at zero and end at 1 or 4 cycles. 3 lines start at -1 and end at zero. 11 differ in both states and 3 in none. No line goes down.">
</picture>

Each line is one of the 31, here called a machine code. Its height is the extra time, in cycles, of the path on which the branch falls through ([exact definition](docs/method.md#the-difference-between-two-paths)). No line goes down. In 3 codes both paths fall through equally often, and the line stays at zero.

## What was measured

An earlier repository, [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu), built 17 small functions without a branch on a secret for RV32IMC, and four versions of clang put one into 82 of 340 builds. These 82 builds are 31 different machine codes. C promises nothing about time, so this is no error of the compiler. Here they run on Ibex and [CV32E40S](https://github.com/openhwgroup/cv32e40s), two cores with such a mode (`data_ind_timing`, and `dataindtiming`, which is on after reset), and for comparison on Ibex `small` and [Hazard3](https://github.com/Wren6991/Hazard3), which have none ([results](docs/settings.md#cores-without-a-mode)).

The 14 exposed codes are 38 builds of 4 functions, and 9 of the 14 belong to [`ct_cmovznz_u64`](https://github.com/can-yazicioglu/constant-time-mcu/blob/v0.1.1/corpus/tierA/a12_cmovznz_u64.c). The 3 hidden ones are all 20 builds of `ct_add128` ([all functions](docs/settings.md#the-functions)).

## An example

clang often turns a select into a branch over one move. On Ibex, in the setting of the figure, branch and move take this many cycles:

```
mode           off    on
taken          2+0=2  3+0=3
falls through  1+1=2  3+1=4
```

With the mode off, the move takes as long as a taken branch costs extra, so both paths take the same time. The mode ends this. 7 of the 14 exposed codes execute four branches on the secret and end 4 cycles apart.

In the 3 hidden codes two different arms happen to take equally long. No code here has two arms with the same instructions. With the mode on and fast memory such arms take equally long if they begin at the same address modulo 4, and otherwise 136 of 240 test programs differ. Slower instruction memory asks for more ([docs/rule.md](docs/rule.md)).

## Other settings

This many of the 31 codes differ in time on Ibex `opentitan` and on CV32E40S if every instruction fetch takes N extra cycles, one at a time or overlapping. The cache is off again, and functions begin on a word boundary. 23→26 (5/2) means 23 with the mode off, 26 with it on, 5 exposed and 2 hidden:

| N | Ibex | CV32E40S | Ibex, overlap |
| --- | --- | --- | --- |
| 0 | 14→25 (14/3) | 14→25 (14/3) | 14→25 (14/3) |
| 1 | 26→26 (2/2) | 26→23 (2/5) | 24→28 (4/0) |
| 2 | 23→26 (5/2) | 25→23 (3/5) | 28→28 (0/0) |
| 3 | 23→26 (5/2) | 25→23 (3/5) | 28→28 (0/0) |

One change at a time:

- **Warm instruction cache on Ibex:** every count up to N = 2 is the one of N = 0.
- **Loads and stores take one cycle more on Ibex:** 15→28 (13/0) for N = 0.
- **Functions begin in the middle of a word:** 16→27 (12/1) for N = 0. For larger N, with one fetch at a time, the mode hides more codes than it exposes.
- **CV32E40S without PC hardening, a protection against injected faults:** 26→25 (2/3) for N = 0, because a branch that is not taken is two cycles cheaper there.

In all 22 settings of [docs/settings.md](docs/settings.md), at both start addresses, at least 21 of the 31 codes differ with the mode on. No line goes down in any of them, but that is no law ([docs/rule.md](docs/rule.md#when-the-mode-hides-a-branch)).

The mode does help where its manual says so. In the setting of the figure, a call that divides by a secret takes 7 cycles for zero and 42 otherwise, and with the mode on always 42 ([docs/promises.md](docs/promises.md)).

## What removes the difference

The 82 builds with a branch on the secret, in the setting of the figure:

| Repair | Builds that branch | Builds whose time differs, off→on |
| --- | --- | --- |
| none | 82 of 82 | 41→59 |
| value barrier in the source | 20 of 82 | 20→0 |
| `ct_add128` in 32-bit halves | 0 of 20 | 0→0 |

A value barrier hides the mask from the compiler. The 20 builds of `ct_add128` keep their branch, which comes from a 64-bit comparison, and at another address or with slower instruction memory their time depends on the secret again. In 32-bit halves the function needs no such comparison. [docs/repairs.md](docs/repairs.md) has the prices.

**For firmware:** treat a branch on a secret as an error in the binary, whatever the core promises. Hide the mask, compare nothing wider than a register, then read the machine code. Run timing tests in the state in which the product runs, because a test in one state does not cover the other.

## How it was checked

- Every run of the test bench gives the right output and executes exactly the instructions that a separate model expects.
- A list of costs, most of them from the manuals, predicts 20,144 counts with fast memory. A replay of the fetches predicts 90,648 with fast and slower memory. Each is the count of one path in a program that was not used to set the two up. None is wrong. Only the replay covers the branch predictor of Hazard3 ([docs/rule.md](docs/rule.md)).
- A second simulator and a second evaluation share only the cores, the programs with their inputs and outputs, and three definitions with the first. All 96,916 counts that were measured both ways, one per input, are equal ([crosscheck/](crosscheck/README.md)).
- Each of 40 planted faults is caught by the check named for it ([results/faults.tsv](results/faults.tsv)).
- [docs/claims.md](docs/claims.md) names the evidence for every sentence on this page.

## Try it

On Ubuntu 24.04, without a compiler for RISC-V:

```
sudo apt-get update
sudo apt-get install -y git \
    make g++ python3 verilator
git clone https://github.com/can-yazicioglu/ct-cycles
cd ct-cycles
make demo
```

The demo builds Ibex and measures the codes of the figure again, in one to two minutes. `make check` runs the tests and compares this page with the results (about six minutes). `make verify` measures everything again (about half an hour). The top of the [Makefile](Makefile) lists the other commands and what they need.

## Limits

- This simulates published source code with an ideal memory. It says nothing about a cold cache, finished chips, power, contention or fault attacks.
- A difference in cycles is not an attack, and nothing was attacked. The observer sees only the total time of a call. By the usual rule, which forbids every branch on a secret, all 31 codes fail in both states.
- `opentitan` is a configuration of Ibex. No OpenTitan firmware was tested. OpenTitan's library guards its select against such a branch ([docs/repairs.md](docs/repairs.md)), and for most keys it switches the mode on together with random dummy instructions, which were off here ([sources](docs/sources.md#documents)).
- All 31 codes come from nine small functions that follow code known to break, and 16 of them from clang 15.0.6 only. No library was compiled, so these numbers are no rates. GCC was not tried. [Frank Denis](docs/sources.md#compilers) saw no such branch from GCC 16.1 in two similar functions.

## Related work

[Deutschmann and others](docs/sources.md#branches-and-the-timing-mode-of-these-cores) proved for the `small` Ibex with its security features on that a branch costs the same either way in the mode, and noted that balanced branches then become possible. For other processors it was known when two arms take the same time ([Dewald and others, Pouyanrad and others](docs/sources.md#balanced-branches)), and [Athalye and others](docs/sources.md#balanced-branches) checked one padded branch on Ibex without the mode. Leakage contracts state what the time of a core may depend on, and [Wang and others](docs/sources.md#what-hardware-can-promise) verified one for the `small` Ibex. [Schneider and others](docs/sources.md#compilers) found branches on secrets in algorithms from cryptographic libraries, and [Liu and others](docs/sources.md#compilers) in whole libraries. [Frank Denis](docs/sources.md#compilers) showed how clang makes such branches for RV32, and [Van Dijck and others](docs/sources.md#compilers) how GCC does in 64-bit comparisons. No source was found that measures what switching such a mode on does to a branch with unequal arms.

## Layout

- `docs/`: explanations
- `bench/`, `rtl/`: test bench
- `ctcycles/`: model, rules, evaluation
- `programs/`: machine code
- `repairs/`: other ways to write `ct_add128`
- `crosscheck/`: second simulator and second evaluation
- `formal/`: a proof about the multiplier of Hazard3
- `tests/`, `tools/`: checks, demo
- `config/`: pinned sources
- `results/`: [tables](results/README.md)

## Licence

MIT ([LICENSE](LICENSE)). The cores and compilers are downloaded and keep their own licences ([THIRD_PARTY.md](THIRD_PARTY.md)). To cite: [CITATION.cff](CITATION.cff).
