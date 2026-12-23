# The second way

This folder measures and evaluates the corpus again, its variants with a value barrier, the programs with two equal arms and the random programs, with memory that answers at once. It also measures the corpus on Ibex with overlapping fetches. It shares the programs, the inputs, the definition of a count and the choice of the two secrets that a difference compares with the rest of the repository, but no code. The exception is `compare.py`, which reads the tables of both ways.

| | First way | Second way |
| --- | --- | --- |
| Core runs in | Verilator | CXXRTL |
| Read with | Verilator | `read_slang` |
| Start code | `runner.S` | `start.S` |
| Model | `isa.py` | `rv32.py` |
| Verdicts | `ctcycles/` | `paths.py` |

CXXRTL is the C++ back end of Yosys, and `read_slang` is one of its front ends for SystemVerilog. The two start programs call the function from other addresses with other instructions. A model of the instructions gives the paths and the expected outputs.

`compare.py` holds the two against each other: every count of every input on Ibex `opentitan` and on CV32E40S, with the mode off and on, and every verdict.

## Use

Ubuntu 24.04 with the packages `clang`, `llvm` and `python3-venv`, and the Python packages of [requirements.txt](../requirements.txt):

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
make crosscheck PYTHON=.venv/bin/python
```

This builds both simulators, measures every program and compares the tables in [results/](results) with the new ones. `python3 crosscheck/compare.py` needs neither.

## Tables

`counts.tsv` holds the corpus, `counts_barrier.tsv` its variants with a value barrier, `counts_arms.tsv` the programs with two equal arms and `counts_random.tsv` the random ones. They have one line for each program, start and input, and one column for each core and mode. `counts_overlap.tsv` holds the corpus with overlapping fetches, for the first input of every path. There the number at the end of a column is the number of extra cycles per fetch. `start` is the entry address of the function modulo 4.

`verdicts.tsv` has one line for each core and program that executes different instructions for different secrets. `off` and `on` are the differences in cycles between two paths, `word` says what the mode does to them: `none` (zero in both), `exposed` (zero only with the mode off), `hidden` (zero only with the mode on), `turned` (the sign changes), `larger`, `smaller` or `same`.

## Clock gates

A CXXRTL model sees the edges of its input clock, not those of a clock that the design derives from it. Both cores contain clock gates, cells that a user of the core supplies. The cells in `rtl/` let the clock pass at all times. This changes nothing for a core that never sleeps, and the test bench fails if one does. CV32E40S also uses the cell to load its hardened control registers. `build.py` changes two lines in a copy of `cv32e40s_csr.sv`, so that these registers have an enable instead.
