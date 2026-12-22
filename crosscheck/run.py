#!/usr/bin/env python3
"""Measures all programs on both cores, with the timing mode off and on.

Writes five tables to results/. counts.tsv, counts_barrier.tsv, counts_arms.tsv and counts_random.tsv
hold the cycles of every run: of the corpus, of its variants with a value barrier, of the programs
with two equal arms and of the random programs. verdicts.tsv has a line for each program of the
corpus whose executed instructions depend on a secret, with the difference in cycles between two
paths in both modes and a word for what the mode does to it. With --check nothing is written, and
the tables have to be the same as before.
"""

import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from cores import BUILD, CORES, HERE, ROOT
from paths import check_counts, compared_inputs, effect, trace_inputs
from programs import ASSEMBLY, load_cells

MODES = ("off", "on")
COUNTS = {"corpus": "counts.tsv", "barrier": "counts_barrier.tsv", "arms": "counts_arms.tsv",
          "random": "counts_random.tsv"}


def job_text(cell, mode_value):
    """Describes all runs of one program to the test bench, see sim/jobs.h."""
    lines = [f"mode {mode_value:x}", f"entry {cell.entry:x}"]
    lines += [f"load {address:x} {data.hex()}" for address, data in cell.segments]
    for item in cell.inputs:
        lines.append("arguments " + " ".join(f"{value:x}" for value in item.arguments))
        lines += [f"fill {address:x} {data.hex()}" for address, data in item.fill]
        lines += [f"want {address:x} {data.hex()}" for address, data in item.want]
        if item.result is not None:
            lines.append(f"result {item.result:x}")
        lines.append(f"run {item.name}")
    return "\n".join(lines) + "\n"


def measure(core, mode, cell):
    """Runs all inputs of one program and returns one count per input."""
    where = f"{core.name}, mode {mode}, {cell.program}, start {cell.start}"
    folder = BUILD / core.name
    wanted_mode = core.mode_values[mode]
    result = subprocess.run([folder / "simulator", folder / "start.bin"],
                            input=job_text(cell, wanted_mode), capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"{where}: {result.stderr.strip()}")
    lines = [line.split() for line in result.stdout.splitlines()]
    if [line[0] for line in lines] != [item.name for item in cell.inputs]:
        raise RuntimeError(f"{where}: a run is missing")
    counts = []
    for name, mode_read, *calls in lines:
        if int(mode_read, 16) & core.mode_mask != wanted_mode:
            raise RuntimeError(f"{where}, {name}: the mode register reads back as {mode_read}")
        first, second = map(int, calls)
        if first != second:
            raise RuntimeError(f"{where}, {name}: first call {first}, second call {second}")
        counts.append(second)
    return counts


def with_results(cell, traces):
    """The program with the outputs of the interpreter as those that the core must produce."""
    return replace(cell, inputs=tuple(replace(item, result=trace.result, want=trace.buffers)
                                      for item, trace in zip(cell.inputs, traces, strict=True)))


def measure_all(cells, jobs):
    """Returns the counts of all programs, by core, mode and position in the list."""
    keys = [(core, mode, index) for core in CORES for mode in MODES for index in range(len(cells))]

    def measure_one(key):
        core, mode, index = key
        return measure(core, mode, cells[index])

    with ThreadPoolExecutor(jobs) as pool:
        return dict(zip(keys, pool.map(measure_one, keys)))


def table(header, rows):
    return "\n".join(["\t".join(header), *sorted("\t".join(map(str, row)) for row in rows)]) + "\n"


def count_table(cells, traces, counts):
    """One line per input, with one column per core and mode."""
    rows = []
    for index, cell in enumerate(cells):
        columns = [counts[core, mode, index] for core in CORES for mode in MODES]
        for column in columns:
            check_counts(cell, traces[index], column)
        rows += [(cell.program, cell.start, item.name, *values)
                 for item, *values in zip(cell.inputs, *columns, strict=True)]
    return table(("program", "start", "input", *(f"{core.name}.{mode}" for core in CORES for mode in MODES)), rows)


def verdict_table(cells, traces, counts):
    """One line per core and program with several paths."""
    rows = []
    for index, cell in enumerate(cells):
        pair = compared_inputs(cell, traces[index])
        if pair is None:
            continue
        a, b = pair
        for core in CORES:
            values = [counts[core, mode, index] for mode in MODES]
            off, on = (value[a] - value[b] for value in values)
            rows.append((core.name, cell.program, cell.start, off, on, effect(off, on)))
    return table(("core", "program", "start", "off", "on", "word"), rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="compare with the tables, write nothing")
    parser.add_argument("--jobs", type=int, default=os.cpu_count(), help="simulators that run at the same time")
    arguments = parser.parse_args()

    tables = {}
    for group, name in COUNTS.items():
        cells = load_cells(ROOT / "programs", group)
        traces = [trace_inputs(cell) for cell in cells]
        if group in ASSEMBLY:
            cells = [with_results(cell, trace) for cell, trace in zip(cells, traces)]
        counts = measure_all(cells, arguments.jobs)
        tables[name] = count_table(cells, traces, counts)
        if group == "corpus":
            tables["verdicts.tsv"] = verdict_table(cells, traces, counts)

    different = False
    for name, text in tables.items():
        path = HERE / "results" / name
        if not arguments.check:
            path.write_text(text)
        elif path.read_text() != text:
            different = True
            print(f"{name}: DIFFERENT")
            continue
        print(f"{name}: {'identical' if arguments.check else 'written'}")
    return different


if __name__ == "__main__":
    sys.exit(main())
