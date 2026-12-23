#!/usr/bin/env python3
"""Measure the main result: the codes that branch on a secret, on Ibex opentitan. Takes a minute or two.

It takes one input for each of the two paths of a code, runs both with the mode off and on, and
prints the counts. The machine code is stored in this repository, so no compiler for RISC-V is
needed. What it prints is measured now, not read from results/.

Usage: python3 tools/demo.py [cv32e40s | cv32e40s-unhardened-pc]
"""
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from ctcycles import bench, cores, measure, pairs, report  # noqa: E402
import download  # noqa: E402

TARGETS = {"ibex-opentitan": "Ibex, configuration opentitan, cache off",
           "cv32e40s": "CV32E40S with PC hardening",
           "cv32e40s-unhardened-pc": "CV32E40S without PC hardening"}
SHOWN = ("ct_sel_and_or.clang18-O1", "ct_cmovznz_u64.clang18-Os", "ct_add128.clang17-O1", "ct_csubq.clang15-O1")


def gap(difference):
    return "same time" if difference == 0 else f"{abs(difference)} apart"


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "ibex-opentitan"
    if target not in TARGETS:
        raise SystemExit(__doc__)
    model = cores.TARGETS[target].model
    download.download(cores.MODELS[model].source)
    cores.build(model)
    compared = [(cell, pairs.pair_of(cell)) for cell in measure.cells_of("corpus")
                if cell.start == 0 and len(cell.paths) > 1]
    jobs = [(cell.program, 0, tuple(next(i for i in cell.function.inputs if i.name == path.inputs[0]) for path in pair))
            for cell, pair in compared]
    counted = {mode: iter(bench.run(target, mode, 0, jobs)) for mode in ("off", "on")}
    words, shown = Counter(), {}
    for cell, _ in compared:
        found = {mode: [next(runs).calls[-1].cycles for _ in range(2)] for mode, runs in counted.items()}
        off, on = (found[mode][0] - found[mode][1] for mode in ("off", "on"))
        words[report.word(off, on)] += 1
        shown[cell.program.name] = [f"{a} and {b}, {gap(a - b)}" for a, b in found.values()]
    print(f"\n{TARGETS[target]}, memory that answers at once, code on a word boundary.")
    print("Cycles of the two paths that a secret selects:\n")
    print(f"{'':30}{'mode off':24}mode on")
    for name in SHOWN:
        off, on = shown[name]
        print(f"{name:30}{off:24}{on}")
    total = sum(words.values())
    print(f"\nOf {total} machine codes, {total - words['none'] - words['exposed']} differ with the mode off "
          f"and {total - words['none'] - words['hidden']} with it on.")
    print(f"The mode exposes the branch in {words['exposed']} of the {total} and hides it in {words['hidden']}.")


if __name__ == "__main__":
    main()
