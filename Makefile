# make demo        the main result, measured in about a minute
# make check       the tests, and every published number against the tables in results/
# make verify      measure everything again and compare it with the tables
# make all         the same, but write the tables, the figure and the list of claims
# make crosscheck  the second simulator and the second evaluation
# make faults      plant every fault and see it caught
# make formal      the proof
# make corpus      compile the programs again (downloads three compilers)
#
# What Ubuntu 24.04 has to provide: git make g++ python3 verilator. Three of the tests compare the
# decoder with LLVM and need llvm-18, too. crosscheck also needs clang and llvm.
# faults, formal and crosscheck need the packages of requirements.txt. Install them into a virtual
# environment (python3-venv) and name its Python: make formal PYTHON=.venv/bin/python
# One of the faults is planted in a compiler run, so faults also needs make corpus once.

PYTHON := python3
TARGETS := ibex-small ibex-opentitan ibex-opentitan-cache cv32e40s cv32e40s-unhardened-pc hazard3-default \
           hazard3-parameters
CTMCU := third_party/constant-time-mcu

.PHONY: demo cores check tests numbers verify sample all crosscheck faults formal corpus

demo:
	$(PYTHON) tools/demo.py

cores:
	$(PYTHON) tools/fetch.py ibex cv32e40s hazard3

check: tests numbers

tests: cores
	$(PYTHON) -m unittest discover tests
	@command -v llvm-objdump-18 > /dev/null || echo "Three tests were skipped. They need the package llvm-18."

# Needs no simulator.
numbers:
	$(PYTHON) -m ctcycles.predict --check
	$(PYTHON) -m ctcycles.report --check
	$(PYTHON) tools/make_figure.py --check
	$(PYTHON) crosscheck/compare.py
	$(PYTHON) tools/plant_faults.py --table
	$(PYTHON) tools/check_claims.py

verify: cores
	$(PYTHON) -m ctcycles.measure --check

# All programs at one memory speed: make sample TARGETS=ibex-small
sample: cores
	$(PYTHON) -m ctcycles.measure --check --waits 0 --targets $(TARGETS)

all: cores
	$(PYTHON) -m ctcycles.measure
	$(PYTHON) -m ctcycles.predict > /dev/null
	$(PYTHON) -m ctcycles.report
	$(PYTHON) tools/make_figure.py
	$(PYTHON) tools/check_claims.py --write

crosscheck: cores
	$(PYTHON) crosscheck/build.py
	$(PYTHON) crosscheck/run.py --check
	$(PYTHON) crosscheck/compare.py

faults: cores
	$(PYTHON) tools/plant_faults.py

formal: cores
	$(PYTHON) formal/prove.py --check

corpus:
	$(PYTHON) tools/fetch.py constant-time-mcu
	$(MAKE) -C $(CTMCU) setup
	$(PYTHON) tools/make_guest.py --check
	$(PYTHON) tools/make_assembly.py --check
	$(CTMCU)/.venv/bin/python tools/make_corpus.py --check
	$(CTMCU)/.venv/bin/python tools/branch_origin.py --check
