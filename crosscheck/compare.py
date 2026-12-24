#!/usr/bin/env python3
"""Compare both ways line by line: every count and every verdict that both have.

results/ holds what the first way found, crosscheck/results/ what the second one found. README.md in
this folder says what the two share. This script needs neither simulator. It fails if a line is missing
on one side. Left out are the verdicts for overlapping fetches without an extra cycle, because that is the
same setting as one fetch at a time.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from ctcycles import measure  # noqa: E402

MODES = ("off", "on")
CORES = {group: ("ibex-opentitan", "cv32e40s") for group in ("barrier", "arms", "random")}
CORES["corpus"] = (*CORES["arms"], "cv32e40s-unhardened-pc")
# Slower memory and a warm cache: the target in results/, the extra cycles per fetch, and the name of the other way.
OTHER_SETTINGS = [
    *((core, wait, f"{core}.{{}}.fetch{wait}") for core in CORES["corpus"] for wait in (1, 2, 3)),
    *(("ibex-opentitan-overlap", wait, f"ibex-opentitan.{{}}.overlap{wait}") for wait in (1, 2, 3)),
    ("ibex-opentitan-slow-data", 0, "ibex-opentitan.{}.data1"),
    *(("ibex-opentitan-slow-data", wait, f"ibex-opentitan.{{}}.fetch{wait}.data1") for wait in (1, 2, 3)),
    ("ibex-opentitan-warm-cache", 0, "ibex-opentitan.{}.cache"),
    *(("ibex-opentitan-warm-cache", wait, f"ibex-opentitan.{{}}.cache.fetch{wait}") for wait in (1, 2))]


def table(path):
    """The head of a table and its lines."""
    head, *lines = (tuple(line.split("\t")) for line in path.read_text().splitlines())
    return head, lines


def first_counts(group):
    """{(program, start, input, setting): cycles}. The tables hold one count for each path."""
    out = {}
    tables = {core: measure.load(group, core) for core in CORES[group]}
    for cell in measure.cells_of(group):
        for path in cell.paths:
            for core, by_path in tables.items():
                for mode in MODES:
                    (cycles,) = by_path[cell.program.name, cell.start, path.number][mode, 0]
                    for name in path.inputs:
                        out[cell.program.name, str(cell.start), name, f"{core}.{mode}"] = str(cycles)
    return out


def first_counts_in_other_settings():
    """The same for the corpus with slower memory or a warm cache, for the first input of every path."""
    tables = {target: measure.load("corpus", target) for target, *_ in OTHER_SETTINGS}
    out = {}
    for cell in measure.cells_of("corpus"):
        for path in cell.paths:
            for target, wait, setting in OTHER_SETTINGS:
                for mode in MODES:
                    (cycles,) = tables[target][cell.program.name, cell.start, path.number][mode, wait]
                    out[cell.program.name, str(cell.start), path.inputs[0], setting.format(mode)] = str(cycles)
    return out


def second_counts(name):
    head, lines = table(HERE / "results" / name)
    return {(*line[:3], setting): cycles for line in lines for setting, cycles in zip(head[3:], line[3:], strict=True)}


def first_verdicts():
    """The differences in every setting, under the name that the setting has on the other side."""
    names = {(core, "0"): core for core in CORES["corpus"]}
    names |= {(target, str(wait)): setting.replace(".{}", "") for target, wait, setting in OTHER_SETTINGS}
    _, lines = table(measure.RESULTS / "differences.tsv")
    return {(names[target, wait], program, start): tuple(verdict) for target, wait, program, start, *verdict in lines
            if (target, wait) != ("ibex-opentitan-overlap", "0")}  # one fetch at a time is the same there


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
    counts = {"of the corpus": (first_counts("corpus"), second_counts("counts.tsv")),
              "with slower memory or a warm cache": (first_counts_in_other_settings(), second_counts("counts_memory.tsv")),
              "with a value barrier": (first_counts("barrier"), second_counts("counts_barrier.tsv")),
              "of equal arms": (first_counts("arms"), second_counts("counts_arms.tsv")),
              "of random programs": (first_counts("random"), second_counts("counts_random.tsv"))}
    answers = [compare(f"counts {what}", *both) for what, both in counts.items()]
    print(f"counts in all: {sum(len(second) for _, second in counts.values()):,}")
    return any([*answers, compare("verdicts", first_verdicts(), second_verdicts())])


if __name__ == "__main__":
    sys.exit(main())
