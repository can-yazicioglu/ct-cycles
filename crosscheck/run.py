#!/usr/bin/env python3
"""Measures four groups of programs on both cores, with the timing mode off and on.

Writes six tables to results/. counts.tsv, counts_barrier.tsv, counts_arms.tsv and counts_random.tsv
hold the cycles of every run: of the corpus, of its variants with a value barrier, of the programs
with two equal arms and of the random programs. counts_memory.tsv holds those of the corpus with
slower memory or a warm cache, for one input of every path. verdicts.tsv has a line for each setting
of core and memory and each program of the corpus whose executed instructions depend on a secret,
with the difference in cycles between two paths in both modes and a word for what the mode does to
it. With --check nothing is written, and the tables have to be the same as before. With --part as
well, only a part of the programs is measured and compared with their lines of the tables.
"""

import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

from cores import CORES, CV32E40S, CV32E40S_UNHARDENED_PC, HERE, IBEX, ROOT, Core
from paths import check_counts, compared_paths, effect, first_inputs, trace_inputs
from programs import ASSEMBLY, load_cells

MODES = ("off", "on")
COUNTS = {"corpus": "counts.tsv", "barrier": "counts_barrier.tsv", "arms": "counts_arms.tsv",
          "random": "counts_random.tsv"}


@dataclass(frozen=True)
class Setting:
    core: Core
    mode: str
    fetch_delay: int = 0  # how much later than in the next cycle a fetch is answered
    data_delay: int = 0   # the same for a load or store
    overlap: bool = False  # the memory accepts a fetch while another one is on its way
    cache: bool = False  # the instruction cache is on, and other calls have filled it

    def name(self, *mode):
        delays = {"overlap" if self.overlap else "fetch": self.fetch_delay, "data": self.data_delay}
        return ".".join([self.core.name, *mode, *(["cache"] if self.cache else []),
                         *(f"{port}{delay}" for port, delay in delays.items() if delay)])

    def __str__(self):
        return self.name(self.mode)


SETTINGS = [Setting(core, mode) for core in CORES for mode in MODES]
# The corpus is measured in more settings.
CORPUS_CORES = (IBEX, CV32E40S, CV32E40S_UNHARDENED_PC)
CORPUS_SETTINGS = [Setting(core, mode) for core in CORPUS_CORES for mode in MODES]
OTHER_SETTINGS = [
    *(Setting(core, mode, delay) for core in CORPUS_CORES for mode in MODES for delay in (1, 2, 3)),
    *(Setting(IBEX, mode, delay, overlap=True) for mode in MODES for delay in (1, 2, 3)),
    *(Setting(IBEX, mode, delay, data_delay=1) for mode in MODES for delay in (0, 1, 2, 3)),
    *(Setting(IBEX, mode, delay, cache=True) for mode in MODES for delay in (0, 1, 2))]
CALLS_FIRST = 50  # with a cache. Ibex clears it for 256 cycles after reset.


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


def measure(setting, cell):
    """Runs all inputs of one program and returns one count per input."""
    core, where = setting.core, f"{setting}, {cell.program}, start {cell.start}"
    wanted_mode = core.mode_values[setting.mode] | (core.cache_bit if setting.cache else 0)
    options = map(str, (setting.fetch_delay, setting.data_delay, int(setting.overlap), CALLS_FIRST if setting.cache else 0))
    result = subprocess.run([core.folder / "simulator", core.folder / "start.bin", *options],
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


def measure_all(cells, settings, jobs):
    """Returns the counts of all programs, by setting and position in the list."""
    keys = [(setting, index) for setting in settings for index in range(len(cells))]

    def measure_one(key):
        setting, index = key
        return measure(setting, cells[index])

    with ThreadPoolExecutor(jobs) as pool:
        return dict(zip(keys, pool.map(measure_one, keys)))


def table(header, rows):
    return "\n".join(["\t".join(header), *sorted("\t".join(map(str, row)) for row in rows)]) + "\n"


def count_table(cells, traces, settings, counts):
    """One line per input, with one column per setting."""
    rows = []
    for index, cell in enumerate(cells):
        columns = [counts[setting, index] for setting in settings]
        for column in columns:
            check_counts(cell, traces[index], column)
        rows += [(cell.program, cell.start, item.name, *values)
                 for item, *values in zip(cell.inputs, *columns, strict=True)]
    return table(("program", "start", "input", *map(str, settings)), rows)


def verdicts(cells, traces, compared, settings, counts):
    """One line per setting of core and memory and per program with several paths. Any measured input
    of a path will do, because check_counts has shown that these take the same time."""
    rows = []
    for index, cell in enumerate(cells):
        for setting in settings:
            if compared[index] and setting.mode == "off":
                off, on = (dict(zip((trace.path for trace in traces[index]), counts[state, index]))
                           for state in (setting, replace(setting, mode="on")))
                a, b = compared[index]
                differences = off[a] - off[b], on[a] - on[b]
                rows.append((setting.name(), cell.program, cell.start, *differences, effect(*differences)))
    return rows


def lines_of(measured, text):
    """The head of a table and those of its lines that belong to these programs."""
    head, *lines = text.splitlines(keepends=True)
    first = head.split("\t").index("program")
    return "".join([head, *(line for line in lines if tuple(line.split("\t")[first:first + 2]) in measured)])


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="compare with the tables, write nothing")
    parser.add_argument("--part", default="1/1", help="2/5 checks every fifth program, starting with the second")
    parser.add_argument("--jobs", type=int, default=os.cpu_count(), help="simulators that run at the same time")
    arguments = parser.parse_args()
    number, parts = map(int, arguments.part.split("/"))
    if not 1 <= number <= parts or parts > 1 and not arguments.check:
        parser.error("--part is a fraction like 2/5 and needs --check")

    tables, measured = {}, set()
    for group in COUNTS:
        cells = load_cells(ROOT / "programs", group)[number - 1::parts]
        measured |= {(cell.program, str(cell.start)) for cell in cells}
        traces = [trace_inputs(cell) for cell in cells]
        if group in ASSEMBLY:
            cells = [with_results(cell, trace) for cell, trace in zip(cells, traces)]
        settings = CORPUS_SETTINGS if group == "corpus" else SETTINGS
        print(f"measuring the group {group}, which takes some minutes", flush=True)
        counts = measure_all(cells, settings, arguments.jobs)
        tables[COUNTS[group]] = count_table(cells, traces, settings, counts)
        if group == "corpus":
            compared = [compared_paths(cell, trace) for cell, trace in zip(cells, traces)]
            rows = verdicts(cells, traces, compared, settings, counts)
            cells, traces = zip(*map(first_inputs, cells, traces))
            counts = measure_all(cells, OTHER_SETTINGS, arguments.jobs)
            tables["counts_memory.tsv"] = count_table(cells, traces, OTHER_SETTINGS, counts)
            rows += verdicts(cells, traces, compared, OTHER_SETTINGS, counts)
            tables["verdicts.tsv"] = table(("setting", "program", "start", "off", "on", "word"), rows)

    different = False
    for name, text in tables.items():
        path = HERE / "results" / name
        if not arguments.check:
            path.write_text(text)
        elif (path.read_text() if parts == 1 else lines_of(measured, path.read_text())) != text:
            different = True
            print(f"{name}: DIFFERENT")
            continue
        print(f"{name}: {'identical' if arguments.check else 'written'}")
    return different


if __name__ == "__main__":
    sys.exit(main())
