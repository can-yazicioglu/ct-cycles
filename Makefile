# make demo        the main result, measured in one to two minutes
# make check       the tests, and the claims of docs/claims.md against the tables in results/ (6 minutes)
# make tests       only the first half of that
# make numbers     only the second half, without a simulator or a download (1 minute)
# make verify      measure every table but the next one again and compare them (half an hour)
# make dummies     the same for the mode with random dummy instructions, results/dummies.tsv (6 minutes)
# make sample      like verify, but without extra cycles per fetch. TARGETS=ibex-small takes one core
# make all         like verify, but write the tables, the figure and the list of claims
# make crosscheck  the second simulator and the second evaluation (15 minutes). GROUPS=corpus takes one group of programs
# make faults      plant every fault and see it caught (50 minutes)
# make formal      the proof about the multiplier of Hazard3 (1 to 3 minutes)
# make proof       the proof about the cores with a timing mode (20 minutes). CORES=cv32e40s takes one of them
# make proof-check check the statements of that proof in a second way (5 minutes)
# make fresh       new random programs, measured and predicted, for example with SEED=7
# make corpus      compile the programs again
# make cores       only download the source code of the cores
#
# The times are for two processors. The cores (third_party/) and the simulators (build/) take up to
# 800 MB of disk and can be deleted at any time. The Python packages take about 220 MB more, and what
# these keep in ~/.cache/YoWASP another 240 MB.
# Ubuntu 24.04 has to provide git make g++ python3 verilator, and for some commands more:
#   check       clang-18 lld-18 llvm-18 for some of the tests and the Python packages for two, which are
#               skipped without them
#   crosscheck  clang llvm and the Python packages of requirements.txt
#   formal, proof, proof-check   the Python packages
#   faults      the Python packages, and make corpus once, because one fault is planted in a compiler run
#   fresh       clang-18
#   corpus      an x86-64 processor, clang-18 lld-18 llvm-18 valgrind python3-venv, a download of 3.8 GB,
#               which stays in ~/.cache/constant-time-mcu, and 6 GB of disk
# The Python packages go into a virtual environment (python3-venv), and make has to know its Python:
#   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
#   make formal PYTHON=.venv/bin/python

PYTHON := python3
TARGETS := ibex-small ibex-opentitan ibex-opentitan-overlap ibex-opentitan-slow-data \
           ibex-opentitan-warm-cache cv32e40s cv32e40s-unhardened-pc hazard3-default hazard3-parameters
CTMCU := third_party/constant-time-mcu
SEED := 1
CORES :=
GROUPS := corpus barrier arms random

.PHONY: demo cores packages check tests numbers verify sample all dummies crosscheck faults formal proof proof-check fresh corpus

demo:
	$(PYTHON) tools/demo.py

cores:
	$(PYTHON) tools/download.py ibex cv32e40s hazard3

packages:
	@$(PYTHON) -c "import numpy, pysat, yowasp_yosys, z3" 2> /dev/null || \
		{ echo "This needs the Python packages of requirements.txt. The top of the Makefile says how to install them."; exit 1; }

check: tests numbers

tests: cores
	$(PYTHON) -m unittest discover tests
	@command -v clang-18 > /dev/null && command -v ld.lld-18 > /dev/null && command -v llvm-objdump-18 > /dev/null || \
		echo "Some tests were skipped. They need the packages clang-18, lld-18 and llvm-18."
	@$(PYTHON) -c "import numpy, pysat" 2> /dev/null || \
		echo "Two tests were skipped. They need the Python packages of requirements.txt."

# Needs no simulator.
numbers:
	$(PYTHON) -m ctcycles.predict --check
	$(PYTHON) -m ctcycles.report --check
	$(PYTHON) tools/make_figure.py --check
	$(PYTHON) tools/make_page.py --check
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
	$(PYTHON) tools/make_page.py
	$(PYTHON) tools/check_claims.py --write

dummies: cores
	$(PYTHON) -m ctcycles.dummies --check

crosscheck: packages cores
	$(PYTHON) crosscheck/build.py
	$(PYTHON) crosscheck/run.py --check --groups $(GROUPS)
	$(PYTHON) crosscheck/compare.py

faults: packages cores
	$(PYTHON) tools/plant_faults.py

formal: packages cores
	$(PYTHON) formal/prove.py --check

proof: packages cores
	$(PYTHON) formal/cores/prove.py --check $(CORES)

proof-check: packages cores
	$(PYTHON) formal/cores/second.py --check $(CORES)

fresh: cores
	$(PYTHON) tools/fresh_programs.py $(SEED)

corpus:
	$(PYTHON) tools/download.py constant-time-mcu
	$(MAKE) -C $(CTMCU) setup
	$(PYTHON) tools/make_guest.py --check
	$(PYTHON) tools/make_assembly.py --check
	$(CTMCU)/.venv/bin/python tools/make_corpus.py --check
	$(CTMCU)/.venv/bin/python tools/branch_origin.py --check
