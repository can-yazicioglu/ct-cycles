# ct-cycles

[![checks](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml/badge.svg)](https://github.com/can-yazicioglu/ct-cycles/actions/workflows/ci.yml)

**Constant-time C, compiled by clang for a RISC-V core with a mode for data-independent timing: when does the mode hide a branch on a secret, and when does it expose it?**

**Answer.** The mode **exposes the branch in 14 of the 31 compiled functions** here in which clang put a branch on a secret, and hides it in 3. The 31 are different machine codes, made from nine small C functions. In the setting described below, a branch that is taken costs extra without the mode. In the 14, the side where it is not taken has extra work that takes exactly as long, so the two cancel until the mode makes both directions cost the same. In the 3, the work on both sides takes equally long.

The core is the open [Ibex](https://github.com/lowRISC/ibex) in its `opentitan` configuration, simulated cycle by cycle from its source code (RTL). In the 14 the total time of a call depends on the secret only once the mode (`data_ind_timing`) is on, and in the 3 only while it is off. In 11 it depends on the secret in both states, and in another 3 in neither. So a timing test in one state does not cover the other. By the usual rule, which forbids every branch on a secret, all 31 fail in both states, so none of this is a reason to leave the mode off. **The mode is not at fault.** What shows in the 14 is that the two sides of the branch take different times.

The nine functions are modelled on code that compilers are known to break, and the 14 codes come from four of them. They were compiled without value barriers, a common repair that [removes the branch](#what-removes-the-difference) from all of the 14. So 14 of 31 does not say how often this happens in a library. This is a simulation of the core, not of OpenTitan firmware. The cache is off, the core inserts no random dummy instructions, memory answers at once (fast memory, no wait states), and functions begin on a word boundary. No other setting measured here exposes more codes.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figure-dark.svg">
  <img src="docs/figure-light.svg" width="340" alt="Slope chart with one line for each of 31 machine codes, from its difference in cycles with the mode off to its difference with the mode on. 14 lines start at zero and end at 1 or 4 cycles. 3 lines start at -1 and end at zero. 11 differ in both states and 3 in neither. No line goes down.">
</picture>

Each line is one machine code, and lines that would cover each other lie side by side. The height is the extra time, in cycles, of the path on which more branches fall through, that is, are not taken ([exact definition](docs/method.md#the-difference-between-two-paths), also for the 6 codes with more than two paths). No line goes down. The [interactive page](https://can-yazicioglu.github.io/ct-cycles/) shows two paths of every code, cycle by cycle.

## When and why

clang can turn a select into a branch over one move, as [Frank Denis](https://www.00f.net/2026/10/09/llvm-compiles-branch-free-code-into-branches-on-risc-v/) showed for 32-bit RISC-V. In 13 of the 14 exposed codes every branch on the secret skips exactly one instruction, mostly a move. In these 13, branch and skipped instruction take this many cycles in the setting of the figure:

```
mode           off    on
taken          2+0=2  3+0=3
falls through  1+1=2  3+1=4
```

In a loop this adds up. An [example](docs/your-function.md#in-a-loop) makes such a select for each of the 32 bits of a secret (clang 18.1.3 at `Os`). In this setting it always takes 296 cycles with the mode off, and 361 plus the number of set bits with it on.

With the mode off and fast memory, a branch costs at least one cycle less if it is not taken. The mode removes this advantage. In the figure, the path on which more branches fall through gets slower, compared with the other path ([exact rule](docs/rule.md#the-rule-as-a-formula)). In the 3 codes with dashed lines no path falls through more often than another.

- **If both took the same time before, the branch is now exposed**, as in the example. Here the equal times are a coincidence of this core and this memory. In the [controls](docs/promises.md#controls), arms that are padded on purpose to make up for the taken branch are exposed as well.
- **If that path was ahead by exactly what it loses, the branch is now hidden.** In the 3 hidden codes this is a coincidence, too, and it ends in other settings. It is no coincidence if both arms hold the same instructions, under conditions that [docs/rule.md](docs/rule.md#when-the-mode-hides-a-branch) names. No code here has such arms.

The manual makes its promises for single instructions ([docs/promises.md](docs/promises.md)), and they help. In the setting of the figure, a call that divides by a secret takes 7 cycles for zero and 42 otherwise, and with the mode on always 42 ([controls](docs/promises.md#controls)).

**Code that keeps its secrets out of branches and addresses does not have this problem.** With the mode on, two runs that begin with a reset, execute the same instructions at the same addresses and use the same data addresses take the same time on Ibex `opentitan` and on CV32E40S, whatever numbers they compute with. A [proof](docs/proof.md) on the source code covers every program and every memory speed, but no interrupts, traps or accesses to control registers. On Ibex it begins with the mode already on, which in reality software has to do.

## Other settings

The numbers change with the setting ([docs/settings.md](docs/settings.md)). [CV32E40S](https://github.com/openhwfoundation/cv32e40s) is the other core here with such a mode. Its PC hardening guards against injected faults, is on after reset and changes what a branch costs. Of the 31 codes the mode exposes and hides this many, over all settings of `docs/settings.md`:

| Setting | Exposed | Hidden |
| --- | --- | --- |
| Fast memory, both cores | 14 | 3 |
| Fast memory, functions that begin in the middle of a word | 12 | 1 |
| Fast memory, CV32E40S without PC hardening | 2 | 1 to 3 |
| Slower data memory only, Ibex | 12 to 13 | 0 to 4 |
| Slower instruction memory, no cache, data memory fast or slower | 0 to 6 | 0 to 9 |

On Ibex with a warm cache the first two rows also hold for slower instruction memory, up to two extra cycles per fetch. In every setting measured at least 21 of the 31 differ with the mode on. Another 67 codes have no branch on a secret and take the same time for every secret.

## What was measured

An earlier repository, [constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu), has 17 small functions without a branch on a secret in the C code. Four versions of clang (15.0.6, 17.0.6, 18.1.3 and 23.1.7, [each on its own](docs/settings.md#the-compiler)) at five optimisation levels give 340 builds for RV32IMC, with the value barriers in the C code (explained below) switched off. These are 98 different machine codes. 82 of the builds, or 31 of the codes, have such a branch.

C promises nothing about time, so this is no error of the compiler. The 14 exposed codes are 38 builds, and 9 of the 14 belong to [`ct_cmovznz_u64`](https://github.com/can-yazicioglu/constant-time-mcu/blob/v0.1.1/corpus/tierA/a12_cmovznz_u64.c). The 3 hidden ones are all 20 builds of `ct_add128`, whose rare side random inputs almost never reach ([all functions](docs/settings.md#the-functions)). The codes also ran on two cores without such a mode, Ibex `small` and [Hazard3](https://github.com/Wren6991/Hazard3) ([results](docs/settings.md#cores-without-a-mode)).

## What removes the difference

The 82 builds with a branch on the secret, in the setting of the figure (38 exposed, 20 hidden, 21 with a difference in both states, 3 in neither):

| Repair | Builds that branch | Builds whose time differs, off→on |
| --- | --- | --- |
| none | 82 of 82 | 41→59 |
| value barrier in the source | 20 of 82 | 20→0 |
| `ct_add128` in 32-bit halves | 0 of 20 | 0→0 |

A value barrier is an empty `asm` statement that hides a value from the compiler, such as the mask of a select. With it all 38 exposed builds lose the branch. The 20 builds of `ct_add128` keep theirs, which comes from a 64-bit comparison. With the mode on, another start address or slower memory can make their time depend on the secret again. In 32-bit halves the function needs no such comparison. [docs/repairs.md](docs/repairs.md) has the prices.

**For firmware:** treat a branch on a secret as an error in the binary, whatever the core promises. Hide the mask, keep to pieces no wider than a register, then read the machine code ([more](docs/repairs.md#a-rule-for-firmware)). Run timing tests in the state in which the product runs, with inputs that reach both sides of every branch.

## How it was checked

- Every run behind these numbers gives the right output and executes exactly the instructions that a separate model expects.
- Two rules predict the counts of programs that were not used to set them up. A list of costs, most of them from the manuals, gets all 20,144 right with fast memory and no branch predictor. A replay of the fetches gets all 90,648 right ([docs/rule.md](docs/rule.md#how-well-they-predict)).
- A second simulator and a second evaluation share only the cores, the programs with their inputs and outputs, and three definitions with the first. All 96,916 counts that were measured both ways are equal ([crosscheck/](crosscheck/README.md)).
- Each of 51 planted faults is caught by the check named for it ([results/faults.tsv](results/faults.tsv)).
- [docs/claims.md](docs/claims.md) names the evidence for the statements and numbers on this page.

## Try it

On Ubuntu 24.04, without a compiler for RISC-V. In a container leave out `sudo` and run `export DEBIAN_FRONTEND=noninteractive` first:

```
sudo apt-get update
sudo apt-get install -y git make g++ python3 verilator
git clone https://github.com/can-yazicioglu/ct-cycles
cd ct-cycles
make demo
```

The demo downloads and builds Ibex, measures the codes of the figure again and compares them with the published numbers, in one to two minutes. `make check` runs the tests and compares this page with the results (about six minutes). `make numbers` is the second half of it and needs only Python 3.10 or later. `make verify` measures the counts in `results/` again (about half an hour). The top of the [Makefile](Makefile) lists the other commands and what they need. [docs/your-function.md](docs/your-function.md) shows how to look at a function of your own.

## Limits

- This simulates published source code with a simple model of the memory. It says nothing about a cold cache, finished chips, power, contention or fault attacks.
- A difference in cycles is not an attack, and nothing was attacked. Elsewhere a branch worth two cycles that runs many times in a call was enough, for keys on an Xtensa microcontroller ([A. Cinal](https://link.springer.com/article/10.1007/s13389-026-00394-y)) and for the password of the boot loader on MSP430 ([T. Goodspeed, 2008](docs/sources.md#balanced-branches)). The observer here sees only the total time of a call (start-to-end timing), exact to the cycle.
- `opentitan` is the name of a configuration of Ibex. The chip of the OpenTitan project has memory of another kind, for which there is no table here ([more](docs/settings.md#memory-speed-and-core)). Its library guards a select against such a branch ([sources](docs/sources.md#compilers)). Above the lowest security level it sets the mode together with random dummy instructions and a jittery clock ([sources](docs/sources.md#documents)). Then a single call tells less, but the mean over many calls still differs in all 25 codes that differ without such instructions ([more](docs/settings.md#random-dummy-instructions)). The clock is not simulated.
- 16 of the 31 codes come from clang 15.0.6 only. No library was compiled. GCC was not tried. It makes such branches as well ([Frank Denis](https://www.00f.net/2026/10/09/llvm-compiles-branch-free-code-into-branches-on-risc-v/), [Van Dijck and others](https://lirias.kuleuven.be/retrieve/09afb6a8-949c-4c10-a923-8afc1fb6be3b), [W. Wong in wolfSSL](docs/sources.md#compilers)).

## Related work

- **On these cores.** [Deutschmann and others](https://arxiv.org/abs/2308.07757) proved for an older version of the `small` Ibex that a branch costs the same either way if the timing mode is built in and on. [Beside their experiment](https://github.com/RPTU-EIS/UPEC-DIT/tree/master/examples/processor-cores/IBEX) they note that balanced branches become possible. lowRISC's own [`dit_test`](https://github.com/lowRISC/ibex/tree/master/examples/sw/simple_system/dit_test) measures a balanced branch with the mode off and on. [Chroniton](https://github.com/anishathalye/chroniton), a tool of Athalye and others, proves on the source code of a core that a whole program takes the same number of cycles for every secret. [Wang and others](https://arxiv.org/abs/2305.06979) verified, without the mode, what the time of the `small` Ibex can depend on. For CV32E40S with the mode on, [FastPath](https://kastner.ucsd.edu/wp-content/uploads/2025/06/admin/dac25-fastpath.pdf) proves that data reach the control of the core only through instructions such as branches, jumps and loads of more than a byte.
- **On other processors.** It was known when two arms take the same time ([Dewald and others](https://link.springer.com/chapter/10.1007/978-3-319-66402-6_25), [Pouyanrad and others](https://www.beetzsee.de/posts/papers/2020-ares-scfmsp.pdf), [Bognar and others](https://vanbulck.net/files/systex26-ipecf.pdf)). Compilers pad arms to the same time on purpose, with the cost of the taken branch counted in, such as those of [GhostRider](https://www.cs.umd.edu/~mwh/papers/ghostrider15.pdf) for a RISC-V processor (2015) and [SecDivCon](https://arxiv.org/abs/2304.13458) for a Cortex-M0. [Winderix and others](https://mici.hu/papers/winderix24ami.pdf) built a branch that costs the same either way into a RISC-V core, and explain why unequal arms still tell the secret.
- **Compilers.** That they put branches on secrets into constant-time code is well known ([Schneider and others](https://arxiv.org/abs/2410.13489), [Liu and others](https://eprint.iacr.org/2026/2653), Frank Denis for 32-bit RISC-V, and for GCC the works named under Limits).

[docs/sources.md](docs/sources.md) has more. None was found that measures what switching such a mode on does to a branch with unequal arms.

## Layout

- `docs/`: explanations, best begun with [rule.md](docs/rule.md), and the interactive page
- `bench/`, `rtl/`: test bench
- `ctcycles/`: model, rules, evaluation
- `programs/`: machine code, inputs and expected outputs
- `examples/`: two functions to try
- `repairs/`: other ways to write `ct_add128`
- `crosscheck/`: second simulator and second evaluation
- `formal/`: proofs about both cores with a mode and the multiplier of Hazard3
- `tests/`, `tools/`: checks, demo
- `config/`: pinned sources
- `results/`: [tables](results/README.md)

## Licence

MIT ([LICENSE](LICENSE)). The cores and compilers are downloaded and keep their own licences ([THIRD_PARTY.md](THIRD_PARTY.md)). To cite: [CITATION.cff](CITATION.cff).
