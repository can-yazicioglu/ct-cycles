#!/usr/bin/env python3
"""Compare both ways line by line: every count of every input, and every verdict.

results/ holds what the first way found, crosscheck/results/ what the second one found. The two share
no code, only the programs, the inputs and the definition of a count. This script needs neither
simulator. It fails if a line is missing on one side.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ctcycles import measure  # noqa: E402

SETTINGS = [(core, mode) for core in ("ibex-opentitan", "cv32e40s") for mode in ("off", "on")]
# The settings with another memory: the name in results/, the mode, the extra cycles per fetch, and the name there.
OTHER_MEMORY = [(f"ibex-opentitan-{memory}", mode, wait, f"ibex-opentitan.{mode}.{there}") for mode in ("off", "on")
                for memory, wait, there in (("overlap", 1, "fetch1"), ("overlap", 2, "fetch2"), ("overlap", 3, "fetch3"),
                                            ("slow-data", 0, "data1"))]


def table(path):
    """The head of a table and its lines."""
    head, *lines = (tuple(line.split("\t")) for line in path.read_text().splitlines())
    return head, lines


def first_counts(group):
    """{(program, start, input, setting): cycles}. The tables hold one count for each path."""
    out = {}
    cells = measure.cells_of(group)
    for core, mode in SETTINGS:
        by_path = measure.load(group, core)
        for cell in cells:
            for path in cell.paths:
                ((cycles,),) = by_path[cell.program.name, cell.start, path.number][mode, 0]
                for name in path.inputs:
                    out[cell.program.name, str(cell.start), name, f"{core}.{mode}"] = str(cycles)
    return out


def first_counts_with_other_memory():
    """The same for the corpus with another memory, for the first input of every path."""
    tables = {target: measure.load("corpus", target) for target, *_ in OTHER_MEMORY}
    out = {}
    for cell in measure.cells_of("corpus"):
        for path in cell.paths:
            for target, mode, wait, setting in OTHER_MEMORY:
                ((cycles,),) = tables[target][cell.program.name, cell.start, path.number][mode, wait]
                out[cell.program.name, str(cell.start), path.inputs[0], setting] = str(cycles)
    return out


def second_counts(name):
    head, lines = table(HERE / "results" / name)
    return {(*line[:3], setting): cycles for line in lines for setting, cycles in zip(head[3:], line[3:], strict=True)}


def first_verdicts():
    """The rows of the setting that both ways measure: memory that answers at once."""
    _, lines = table(measure.RESULTS / "differences.tsv")
    cores = {core for core, _ in SETTINGS}
    return {(core, program, start): tuple(verdict) for core, wait, call, program, start, *verdict in lines
            if core in cores and wait == "0"}


def second_verdicts():
    _, lines = table(HERE / "results/verdicts.tsv")
    return {line[:3]: line[3:] for line in lines}


def compare(what, first, second):
    different = [key for key in first.keys() | second.keys() if first.get(key) != second.get(key)]
    for key in sorted(different)[:20]:
        print(f"{' '.join(key)}: {first.get(key, 'missing')} here, {second.get(key, 'missing')} there")
    print(f"{what}: {len(different)} of {len(first)} differ" if different else f"{what}: all {len(first)} are equal")
    return bool(different)


def main():
    answers = [compare("counts of the corpus", first_counts("corpus"), second_counts("counts.tsv")),
               compare("counts with another memory", first_counts_with_other_memory(),
                       second_counts("counts_memory.tsv")),
               compare("counts with a value barrier", first_counts("barrier"), second_counts("counts_barrier.tsv")),
               compare("counts of equal arms", first_counts("arms"), second_counts("counts_arms.tsv")),
               compare("counts of random programs", first_counts("random"), second_counts("counts_random.tsv")),
               compare("verdicts", first_verdicts(), second_verdicts())]
    return any(answers)


if __name__ == "__main__":
    sys.exit(main())
