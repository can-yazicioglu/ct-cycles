# The second way

This folder measures and evaluates the corpus again, in the 22 settings of [docs/settings.md](../docs/settings.md) on Ibex `opentitan` and on CV32E40S. With memory that answers at once it also measures the variants with a value barrier, the programs with two equal arms and the random programs. With the rest of the repository it shares the source code of the cores, the programs with their inputs and expected outputs, and three definitions: what a count is, with and without a warm cache, how the memory behaves and what it holds behind a function, and what a difference is, with its two paths, their order and the words for it. It shares no other code, except that `compare.py` reads the tables of both ways.

| | First way | Second way |
| --- | --- | --- |
| Core runs in | Verilator | CXXRTL |
| Read with | Verilator | `read_slang` |
| Debug support | left out | built in |
| Start code | `runner.S` | `start.S` |
| Model | `isa.py` | `rv32.py` |
| Verdicts | `ctcycles/` | `paths.py` |

CXXRTL is the C++ back end of Yosys, and `read_slang` is one of its front ends for SystemVerilog. The debug support is that of CV32E40S, which has it by default. The two start programs stand at other addresses and have other code around the call. Both lead into it from an aligned address, with one `nop` and with four, and stop the clock with the first instruction after the return. A model of the instructions gives the paths, and the expected outputs of the programs that come without them. The second simulator compares outputs and does not see which instructions the core retires.

`compare.py` holds the two against each other: every count that both have, on Ibex `opentitan` and on CV32E40S, with the mode off and on, and every verdict that both have.

## Use

Ubuntu 24.04 with the packages `git`, `make`, `clang`, `llvm` and `python3-venv`, and the Python packages of [requirements.txt](../requirements.txt):

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
make crosscheck PYTHON=.venv/bin/python
```

This builds both simulators, measures the programs named above and compares the tables in [results/](results) with the new ones. `python3 crosscheck/compare.py` needs neither.

## Tables

`counts.tsv` holds the corpus, `counts_barrier.tsv` its variants with a value barrier, `counts_arms.tsv` the programs with two equal arms and `counts_random.tsv` the random ones. They have one line for each program, start and input, and one column for each core and mode. `counts_memory.tsv` holds the corpus with slower memory and with a warm cache, for the first input of every path. There the end of a column says what comes later and by how many cycles: `fetch2` a fetch if the memory serves one at a time, `overlap2` a fetch if they overlap, and `data1` a load or store. With `cache` the instruction cache of Ibex is on, and 50 calls or more have filled it. `start` is the entry address of the function modulo 4.

`verdicts.tsv` has one line for each setting of core and memory, named in the same way, and each program and start of the corpus that branches on a secret. `off` and `on` are the differences in cycles between two paths, `word` says what the mode does to them: `none` (zero in both), `exposed` (zero only with the mode off), `hidden` (zero only with the mode on), `turned` (the sign changes), `larger`, `smaller` or `same`.

## Clock gates

A CXXRTL model sees the edges of its input clock, not those of a clock that the design derives from it. Both cores contain clock gates, cells that a user of the core can replace. The cells in `rtl/` let the clock pass at all times. This changes nothing for a core that never sleeps, and the test bench fails if one does. CV32E40S also uses the cell to load its hardened control registers. `build.py` changes two lines in a copy of `cv32e40s_csr.sv`, so that these registers have an enable instead.
