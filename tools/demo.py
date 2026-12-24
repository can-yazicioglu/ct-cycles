#!/usr/bin/env python3
"""Measure the main result: the codes that branch on a secret, on Ibex opentitan. Takes a minute or two.

It runs one input for each of the two paths of a code that are compared, with the mode off and on, and
prints the counts of four codes. The machine code is stored in this repository, so no compiler for RISC-V
is needed. What it prints is measured now, not read from results/. Then it compares every difference with
the published one and fails if one differs.

Usage: python3 tools/demo.py [cv32e40s | cv32e40s-unhardened-pc]
"""
import csv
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


def published(target):
    """The difference of every code with the mode off and on, in the setting of the demo."""
    with open(measure.RESULTS / "differences.tsv", newline="") as table:
        return {line["program"]: (int(line["off"]), int(line["on"])) for line in csv.DictReader(table, delimiter="\t")
                if (line["target"], line["wait"], line["start"]) == (target, "0", "0")}


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "ibex-opentitan"
    if target not in TARGETS:
        raise SystemExit(__doc__)
    model = cores.TARGETS[target].model
    download.download(cores.MODELS[model].source)
    cores.build(model)
    compared = [(cell, pairs.pair_of(cell)) for cell in measure.cells_of("corpus")
                if cell.start == 0 and len(cell.paths) > 1]
    jobs = [(cell.program, 0, bench.repeat(
        [next(i for i in cell.function.inputs if i.name == path.inputs[0]) for path in pair], target))
            for cell, pair in compared]
    cells = [cell for cell, _ in compared]
    counted = {mode: measure.counts(cells, jobs, bench.run(target, mode, 0, jobs)) for mode in ("off", "on")}
    words, shown, differences = Counter(), {}, {}
    for cell, pair in compared:
        found = {mode: [min(cycles[cell.program.name, 0, path.number]) for path in pair] for mode, cycles in counted.items()}
        off, on = (found[mode][0] - found[mode][1] for mode in ("off", "on"))
        differences[cell.program.name] = off, on
        words[report.word(off, on)] += 1
        shown[cell.program.name] = [f"{a} and {b}, {gap(a - b)}" for a, b in found.values()]
    print(f"\n{TARGETS[target]}, memory that answers at once, code on a word boundary.")
    print(f"Cycles of the two paths that a secret selects, first the one on which the branch falls through.\n"
          f"{len(SHOWN)} of the {len(shown)} codes as examples:\n")
    print(f"{'':30}{'mode off':24}mode on")
    for name in SHOWN:
        off, on = shown[name]
        print(f"{name:30}{off:24}{on}")
    total = sum(words.values())
    others = differences.items() ^ published(target).items()
    if others:
        raise SystemExit("These are not the differences in results/differences.tsv: " + ", ".join(sorted({name for name, _ in others})))
    print(f"\nAll {total} differences are those in results/differences.tsv, in the lines with {target}, wait 0 and start 0.\n"
          "A code has the name of the first build that gives it.")
    result = {"codes": total, **{name: words[name] for name in ("exposed", "hidden", "none")}}
    result["both"] = total - sum(words[name] for name in ("exposed", "hidden", "none"))
    print("Of {codes} machine codes, {both} differ in both states, {exposed} only with the mode on, {hidden} only with it off, "
          "and {none} in neither.\n"
          "The mode exposes the branch in {exposed} of the {codes} and hides it in {hidden}.".format_map(result))


if __name__ == "__main__":
    main()
