# The second way

This folder measures and evaluates the corpus again, its variants with a value barrier, the programs with two equal arms and the random programs, with memory that answers at once. It shares the programs, the inputs and the definition of a count with the rest of the repository, but no code. The exception is `compare.py`, which reads the tables of both ways.

| | First way | Second way |
|---|---|---|
| Simulator | Verilator | CXXRTL, the C++ back end of Yosys |
| Reads SystemVerilog with | the front end of Verilator | the front end `read_slang` of Yosys |
| Program around the function | `bench/runner.S` | `start/start.S`, other addresses, other instructions |
| Model of the instructions | `ctcycles/isa.py` | `rv32.py` |
| Paths, pairs and verdicts | `ctcycles/` | `paths.py` |

`compare.py` holds the two against each other: every count of every input on Ibex `opentitan` and on CV32E40S, with the mode off and on, and every verdict.

## Use

Ubuntu 24.04 with the packages `clang`, `llvm` and `python3-venv`, and the Python packages of [requirements.txt](../requirements.txt):

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
make crosscheck PYTHON=.venv/bin/python
```

This builds both simulators, measures every program and compares the tables in [results/](results) with the new ones. `python3 crosscheck/compare.py` needs neither.

## Tables

`counts.tsv` holds the corpus, `counts_barrier.tsv` its variants with a value barrier, `counts_arms.tsv` the programs with two equal arms and `counts_random.tsv` the random ones. They have one line for each program, start and input, and one column for each core and mode. `start` is the entry address of the function modulo 4.

`verdicts.tsv` has one line for each core and program that executes different instructions for different secrets. `off` and `on` are the differences in cycles between two paths, `word` says what the mode does to them: `none` (zero in both), `exposed` (zero only with the mode off), `hidden` (zero only with the mode on), `turned` (the sign changes), `larger`, `smaller` or `same`.

## Clock gates

A CXXRTL model sees the edges of its input clock, not those of a clock that the design derives from it. Both cores contain clock gates, cells that a user of the core supplies. The cells in `rtl/` let the clock pass at all times. This changes nothing for a core that never sleeps, and the test bench fails if one does. CV32E40S also uses the cell to load its hardened control registers. `build.py` changes two lines in a copy of `cv32e40s_csr.sv`, so that these registers have an enable instead.
