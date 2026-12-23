# ct-cycles

[![checks](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml/badge.svg)](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml)

**Constant-time C, a compiler and a RISC-V core with a timing mode. When does the mode hide a branch on a secret, and when does it expose it?**

Compilers sometimes turn constant-time C back into a branch on the secret. [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu) found this in 82 of 340 RV32IMC builds of 17 small functions. The cores [Ibex](https://github.com/lowRISC/ibex) and [CV32E40S](https://github.com/openhwgroup/cv32e40s) have a timing mode in which a branch that falls through costs as much as a taken one. This repository simulates them from their public source code and counts cycles.

**Answer.** With the mode on, what is left is the work behind the branch. So the mode hides a branch whose two sides take equally long. It exposes a branch that skips exactly as much work as a taken branch costs extra, because the two cancel only while the mode is off.

The 82 builds are 31 different machine codes. On Ibex in its `opentitan` configuration, with the cache off, memory that answers at once and functions that begin on a word boundary, the mode exposes the branch in 14 of the 31 codes and hides it in 3. Another 11 differ in both states, and 3 in neither.

This is no fault of the mode. The manuals promise the same cost for a branch, taken or not, and nothing about the work behind it ([docs/promises.md](docs/promises.md)). The branch is there in both states. The mode only changes whether the total time shows it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figure-dark.svg">
  <img src="docs/figure-light.svg" width="396" alt="Slope chart with one line for each of 31 machine codes, from its difference in cycles with the mode off to its difference with the mode on. 14 lines start at zero and end at 1 or 4 cycles. 3 lines start at -1 and end at zero. 11 differ in both states and 3 in none.">
</picture>

Each line is one machine code. Its height is the extra time, in cycles, of the path on which the branch falls through. Codes with more than two paths are compared at two secrets ([docs/method.md](docs/method.md)).

## Why

clang often turns a select into a branch over one move. With the mode off, skipping the move saves one cycle and the taken branch costs one more. Branch plus move, in cycles:

```
mode           off    on
taken          2+0=2  3+0=3
falls through  1+1=2  3+1=4
```

The two paths took the same time by coincidence, and the mode ends the coincidence. Of the 14 codes, 7 execute one branch on the secret and end 1 cycle apart. The other 7 execute 4 and end 4 cycles apart. One function, `ct_cmovznz_u64`, accounts for 9 of the 14.

The 3 hidden codes are another coincidence. With slower memory and no cache none of them stays hidden. It is no coincidence only if both sides hold the same instructions, and none of the 31 codes has two such sides ([docs/rule.md](docs/rule.md)).

That a fixed cost per branch cannot hide which instructions run is no surprise. But a timing test with the mode off passes 17 of the 31 codes, and 14 of these fail once the mode is on.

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

PC hardening guards against injected faults. In no setting does the mode bring the number to zero. It does help where its manual says so: on Ibex a call that divides by a secret takes 7 or 42 cycles with the mode off and always 42 with it on ([docs/promises.md](docs/promises.md)). [docs/settings.md](docs/settings.md) has more settings.

## What removes the difference

The 82 builds with a branch on the secret, in the setting of the figure:

| Repair | Builds that branch | Time differs, off → on |
| --- | --- | --- |
| none | 82 of 82 | 41 → 59 |
| value barrier in the source | 20 of 82 | 20 → 0 |
| `ct_add128` in 32-bit halves | 0 of 20 | 0 → 0 |

A value barrier hides the mask from the compiler, for 2 cycles in the median. It does not help `ct_add128`, where the compiler makes the branch when it splits a 64-bit comparison. Added in 32-bit halves, the function needs no comparison and is 4 cycles faster ([docs/repairs.md](docs/repairs.md)).

**For firmware:** treat a branch on a secret as an error in the binary, whatever the core promises. Hide the mask, compare nothing wider than a register, then read the machine code. Use the mode for division, and test in the state in which the product runs.

## How it was checked

- Every run gives the right output and executes exactly the instructions that a separate model expects.
- A rule that knows only the executed instructions and a few costs predicts 13,616 counts of programs that played no part in making it, for fast memory and no branch predictor. A second one also replays how a core fetches and predicts 68,080 for all memory speeds. None is wrong ([docs/rule.md](docs/rule.md)).
- A second simulator and a second evaluation share no code with the first. For Ibex `opentitan` and CV32E40S with fast memory all 55,976 counts are equal.
- 36 planted faults, on every layer, are each caught by the check named for them.

## Try it

On Ubuntu 24.04, without a compiler for RISC-V:

```
sudo apt-get update
sudo apt-get install git make g++ python3 verilator
git clone https://github.com/can-yazicioglu/ct-cycles
cd ct-cycles
make demo
```

The demo takes one to two minutes. `make check` runs the tests and compares the numbers on this page with the results (about five minutes). `make verify` measures everything again (about an hour).

## Limits

- This is a simulation of published source code with an ideal memory. It says nothing about finished chips, power, contention or fault attacks.
- A difference in cycles is not an attack, and nothing was attacked. The observer sees only the total time.
- `opentitan` is the name of a configuration of Ibex. No OpenTitan firmware was tested. The random dummy instructions that both cores can insert were off.
- In 22 of the 31 codes the secret also chooses data addresses. Here all addresses are equally fast, so this does not show.
- It covers 17 functions, four versions of clang and five levels, and makes no statement about current libraries.

## Related work

Deutschmann and others proved for the two-stage pipeline of Ibex that the mode makes a branch independent of its operands, and noted that it then allows balanced branches. Dewald and others and Pouyanrad and others have the balance condition for processors with and without an extra cost for a taken branch. Frank Denis showed how clang makes these branches for RV32, and how to avoid them. [docs/sources.md](docs/sources.md) names more.

## Layout

`bench/`, `rtl/` test bench · `ctcycles/` model, rules, evaluation · `programs/`, `repairs/` machine code and sources · `crosscheck/` second way · `formal/` proof for a multiplier · `tests/`, `tools/` checks and demo · `results/` all tables ([what is in them](results/README.md))

## Licence

MIT ([LICENSE](LICENSE)). The cores and the compilers are fetched, not copied, and keep their own licences ([THIRD_PARTY.md](THIRD_PARTY.md)). To cite this repository: [CITATION.cff](CITATION.cff).
