# ct-cycles

[![checks](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml/badge.svg)](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml)

**Constant-time C, compiled by clang for a RISC-V core with a mode for data-independent timing: when does the mode hide a branch on a secret, and when does it expose it?**

**Answer.** On the open core [Ibex](https://github.com/lowRISC/ibex) in its `opentitan` configuration, the mode **exposes the branch in 14 of 31 machine codes**: the total time of a call depends on the secret only once the mode is on. In 3 it is the other way round, and the mode hides the branch. In 11 the time depends on the secret in both states, and in 3 in neither. Four versions of clang, at five levels each, made 98 different codes from 17 small functions. These 31 have a branch on a secret. In the other 67 the time never depends on the secret. This is a simulation of the core, not of OpenTitan firmware, with the cache off, memory that answers at once (no wait states) and functions on a word boundary.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figure-dark.svg">
  <img src="docs/figure-light.svg" width="340" alt="Slope chart with one line for each of 31 machine codes, from its difference in cycles with the mode off to its difference with the mode on. 14 lines start at zero and end at 1 or 4 cycles. 3 lines start at -1 and end at zero. 11 differ in both states and 3 in none. No line goes down.">
</picture>

Each line is one machine code. Its height is the extra time, in cycles, of the path on which the branch falls through ([exact definition](docs/method.md#the-difference-between-two-paths)). No line goes down. In 3 codes every path falls through equally often, and the line stays at zero.

**In other settings the numbers change** ([docs/settings.md](docs/settings.md)). If only the instruction memory gets slower, most of the 31 differ in both states, and the mode exposes 0 to 5 and hides 0 to 2. A warm cache can bring the first numbers back. [CV32E40S](https://github.com/openhwgroup/cv32e40s), the other core here with such a mode, has the same 14 and 3 in the setting of the figure if its PC hardening is on, as after reset. Over 22 settings and two start addresses the mode exposes 0 to 14 of the 31 codes and hides 0 to 9, and at least 21 differ with the mode on.

## When and why

clang often turns a select into a branch over one move. On Ibex, in the setting of the figure, branch and move take this many cycles:

```
mode           off    on
taken          2+0=2  3+0=3
falls through  1+1=2  3+1=4
```

With the mode off, a branch costs one cycle less if it is not taken. The mode removes this advantage, so the path on which the branch falls through gets slower, compared with the other path ([exact rule](docs/rule.md#the-rule-in-one-line)).

- **If both took the same time before, the branch is now exposed**, as in the example. In 13 of the 14 exposed codes every branch on the secret skips one instruction. 7 of the 14 execute four branches on the secret and end 4 cycles apart.
- **If that path was ahead by exactly what it loses, the branch is now hidden.** In the 3 hidden codes this is a coincidence. It is none if both arms hold the same instructions and end with a jump, but even then their places in memory count ([docs/rule.md](docs/rule.md#when-the-mode-hides-a-branch)). No code here has such arms.

None of this is a fault of the mode, or a reason to leave it off. The manual promises the same cost for a branch, taken or not, and nothing about the code after it ([docs/promises.md](docs/promises.md)). The mode does help where its manual says so. In the setting of the figure, a call that divides by a secret takes 7 cycles for zero and 42 otherwise, and with the mode on always 42 ([controls](docs/promises.md#controls)).

## What was measured

An earlier repository, [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu), has 17 small functions without a branch on a secret in the C code. Of its 340 builds for RV32IMC, 82 have such a branch, and these are the 31 machine codes. C promises nothing about time, so this is no error of the compiler. The 14 exposed codes are 38 builds of 4 functions, and 9 of the 14 belong to [`ct_cmovznz_u64`](https://github.com/can-yazicioglu/constant-time-mcu/blob/v0.1.1/corpus/tierA/a12_cmovznz_u64.c). The 3 hidden ones are all 20 builds of `ct_add128` ([all functions](docs/settings.md#the-functions)). For comparison, the codes also ran on two cores without such a mode, Ibex `small` and [Hazard3](https://github.com/Wren6991/Hazard3) ([results](docs/settings.md#cores-without-a-mode)).

## What removes the difference

The 82 builds with a branch on the secret, in the setting of the figure:

| Repair | Builds that branch | Builds whose time differs, off→on |
| --- | --- | --- |
| none | 82 of 82 | 41→59 |
| value barrier in the source | 20 of 82 | 20→0 |
| `ct_add128` in 32-bit halves | 0 of 20 | 0→0 |

A value barrier is an empty `asm` statement that hides a value from the compiler, such as the mask of a select. The 20 builds of `ct_add128` keep their branch, which comes from a 64-bit comparison, and at another address or with slower instruction memory their time depends on the secret again. In 32-bit halves the function needs no such comparison. [docs/repairs.md](docs/repairs.md) has the prices.

**For firmware:** treat a branch on a secret as an error in the binary, whatever the core promises. Hide the mask, compare nothing wider than a register, shift no such number by a secret amount, then read the machine code. Run timing tests in the state in which the product runs, because a test in one state does not cover the other.

## How it was checked

- Every run of the test bench gives the right output and executes exactly the instructions that a separate model expects.
- A list of costs, most of them from the manuals, predicts 20,144 counts with fast memory. A replay of the fetches predicts 90,648 with fast and slower memory. Each is the count of one path in a program that was not used to set the two up. None is wrong ([docs/rule.md](docs/rule.md#how-well-they-predict)).
- A second simulator and a second evaluation share only the cores, the programs with their inputs and outputs, and three definitions with the first. All 96,916 counts that were measured both ways, one per input, are equal ([crosscheck/](crosscheck/README.md)).
- Each of 40 planted faults is caught by the check named for it ([results/faults.tsv](results/faults.tsv)).
- [docs/claims.md](docs/claims.md) names the evidence for every sentence on this page.

## Try it

On Ubuntu 24.04. No compiler for RISC-V is needed:

```
sudo apt-get update
sudo apt-get install -y git make g++ python3 verilator
git clone https://github.com/can-yazicioglu/ct-cycles
cd ct-cycles
make demo
```

The demo builds Ibex and measures the codes of the figure again, in one to two minutes. `make check` runs the tests and compares this page with the results (about six minutes). `make verify` measures everything again (about half an hour). The top of the [Makefile](Makefile) lists the other commands and what they need.

## Limits

- This simulates published source code with an ideal memory. It says nothing about a cold cache, finished chips, power, contention or fault attacks.
- A difference in cycles is not an attack, and nothing was attacked. On an Xtensa microcontroller a branch worth two cycles was enough to recover keys ([A. Cinal](docs/sources.md#compilers)). The observer sees only the total time of a call. By the usual rule, which forbids every branch on a secret, all 31 codes fail in both states.
- No OpenTitan firmware was tested, and the chip keeps its code in slower memory. OpenTitan's library guards its select against such a branch ([docs/repairs.md](docs/repairs.md)). For keys above the lowest security level it switches the mode on together with a jittery clock and random dummy instructions, and neither is simulated here ([sources](docs/sources.md#documents)).
- All 31 codes come from nine small functions that follow code known to break, and 16 of them from clang 15.0.6 only. No library was compiled, so these numbers are no rates. GCC was not tried. It makes such branches as well ([Frank Denis, Van Dijck and others, wolfSSL](docs/sources.md#compilers)).

## Related work

- **On these cores.** [Deutschmann and others](docs/sources.md#branches-and-the-timing-mode-of-these-cores) proved for the `small` Ibex with its security features on that a branch costs the same either way in the mode, and noted that balanced branches then become possible. lowRISC's own [`dit_test`](docs/sources.md#branches-and-the-timing-mode-of-these-cores) measures a branch with two equal arms with the mode off and on. [Athalye and others](docs/sources.md#balanced-branches) checked one padded branch on Ibex without the mode.
- **On other processors.** When two arms take the same time was known ([Dewald and others, Pouyanrad and others, Bognar and others](docs/sources.md#balanced-branches)). [Winderix and others](docs/sources.md#balanced-branches) built a branch that costs the same either way into a RISC-V core, and explain why unequal arms still tell the secret.
- **Leakage contracts** state what the time of a core may depend on. [Wang and others](docs/sources.md#what-hardware-can-promise) verified one for the `small` Ibex.
- **Compilers.** That they put branches on secrets into constant-time code is well known ([Schneider and others, Liu and others, Frank Denis, Van Dijck and others, wolfSSL](docs/sources.md#compilers)).

No source was found that measures what switching such a mode on does to a branch with unequal arms.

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
