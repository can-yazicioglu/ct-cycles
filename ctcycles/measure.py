"""Measure groups of programs on the targets of cores.py.

This writes one table to results/ for each group and each target that runs it. A row is one path of
one program, that is the executed instructions with the direction of every branch. A column is one
mode at one memory speed, and a cell holds the cycles that this path takes.
Before a count is written, every run has to give the right outputs, the core has to execute exactly
the instructions of the path, and all inputs that were run on a path have to take the same number of
cycles. The last one does not hold for the groups `control` and `operand`, which have instructions
that take longer for some operands.

Usage: python3 -m ctcycles.measure [--groups corpus barrier ...] [--targets ibex-small ...]
       python3 -m ctcycles.measure --check [...] [--waits 0 ...] [--seed 1]   compare with the committed tables
"""
import argparse
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import NamedTuple

from . import assembly, bench, cores, programs, trace

RESULTS = programs.ROOT / "results"
WAITS = (0, 1, 2, 3)
# The operand programs ask about single instructions, so one memory speed is enough.
WAITS_OF = {group: (0,) if group == "operand" else WAITS for group in programs.GROUPS}
# Here two inputs with the same path may take different times, because of a division, `mulh`, `mulhsu` or an address that is
# not aligned.
OPERANDS_COUNT = ("control", "operand")


class Path(NamedTuple):
    """The executed instructions of a program with the direction of every branch, and the inputs that lead to them."""
    number: int
    inputs: tuple
    steps: tuple


class Cell(NamedTuple):
    program: object
    start: int
    function: object
    paths: tuple

    def path_of(self, input_name):
        return next(p for p in self.paths if input_name in p.inputs)


class WrongPath(Exception):
    pass


def cells_of(group):
    """The programs of a group in programs/."""
    return cells_from(*programs.load_group(group))


def cells_from(listing, functions):
    """Every program at every start, with its paths in the order of their first input."""
    out = []
    for program in listing:
        for start, code in sorted(program.code.items()):
            function = functions[program.function]
            runs = trace.run_all(code, function)
            if program.group in assembly.GROUPS:
                # These inputs carry no expected outputs, so the core has to agree with the model.
                function = function._replace(inputs=tuple(
                    r.input._replace(result=r.result, want=r.buffers) for r in runs))
            found = {}
            for r in runs:
                found.setdefault(r.path, []).append(r)
            out.append(Cell(program, start, function, tuple(
                Path(n, tuple(r.input.name for r in runs), runs[0].steps)
                for n, runs in enumerate(found.values()))))
    return out


def runs_of(cell, target_name):
    """The runs of a cell, as the inputs of their calls. There is one run for each input. For a warm cache there is one for
    each of the first two inputs of every path, and it begins with rounds in which every path has its turn, so that the cache
    also holds what the other secrets have left."""
    target = cores.TARGETS[target_name]
    if not target.warm_up:
        return bench.repeat(cell.function.inputs, target_name)
    by_name = {case.name: case for case in cell.function.inputs}
    turns = [by_name[name] for path in cell.paths for name in path.inputs[:2]]
    rounds = -(-target.warm_up // len(turns))
    return [turns * rounds + [case] * target.calls for case in turns]


def counts(cells, jobs, outcomes, settled=True):
    """The cycles of the last call of every run, by (program, start, path). Several values mean that inputs with the same
    path took different times. Every call has to execute the instructions of the path of its input. If the counts have to be
    `settled`, the last two calls of a run must not differ."""
    expected = {}  # (program, start, input) to the path of the model, with its hash as the bench computes it
    for cell in cells:
        for path in cell.paths:
            path_hash = bench.path_hash(step.instruction.address for step in path.steps)
            for name in path.inputs:
                expected[cell.program.name, cell.start, name] = path.number, path_hash, len(path.steps)
    runs = [(program.name, start, run) for program, start, listed in jobs for run in listed]
    out = {}
    for (program, start, inputs), outcome in zip(runs, outcomes, strict=True):
        for case, call in zip(inputs, outcome.calls, strict=True):
            number, *path = expected[program, start, case.name]
            if [call.path_hash, call.instructions] != path:
                raise WrongPath(f"{program} {start} {case.name}: the core did not follow the path of the model")
        before, last = (call.cycles for call in outcome.calls[-2:])
        if settled and before != last:
            raise WrongPath(f"{program} {start} {case.name}: the last two calls take {before} and {last} cycles")
        out.setdefault((program, start, number), set()).add(last)
    return out


def text_of(values):
    return ",".join(map(str, sorted(values)))


def refuse_two_times(counted):
    """Fail if inputs with the same path took different times."""
    for key, values in counted.items():
        if len(values) > 1:
            raise WrongPath(f"{key}: inputs with the same path took {text_of(values)} cycles")


def measure(cells, target_name, waits, workers, seed=0, settled=True):
    """Run these programs on one target. Returns {(mode, wait): counts by program, start and path}."""
    target = cores.TARGETS[target_name]
    cores.build(target.model)
    settings = [(mode, wait) for mode in target.modes for wait in waits]
    jobs = [(c.program, c.start, runs_of(c, target_name)) for c in cells]
    with ThreadPoolExecutor(workers) as pool:
        outcomes = pool.map(lambda s: bench.run(target_name, *s, jobs, seed), settings)
        return {s: counts(cells, jobs, o, settled) for s, o in zip(settings, outcomes)}


def is_measured(group, target_name):
    only = cores.TARGETS[target_name].only
    return not only or group in only


def table(group, target_name, waits, workers, seed=0):
    cells = [c for c in cells_of(group)
             if cores.TARGETS[target_name].misaligned_loads or c.program.name != "control.misaligned-load"]
    columns = measure(cells, target_name, waits, workers, seed)
    if group not in OPERANDS_COUNT:
        for column in columns.values():
            refuse_two_times(column)
    rows = ["\t".join(["program", "start", "path"] + [f"{mode}.{wait}" for mode, wait in columns])]
    for cell in cells:
        for path in cell.paths:
            key = cell.program.name, cell.start, path.number
            rows.append("\t".join([cell.program.name, str(cell.start), str(path.number)] +
                                  [text_of(c[key]) for c in columns.values()]))
    return "\n".join(rows) + "\n"


def with_columns(text, head):
    """A committed table with only the columns that `head` names."""
    lines = [line.split("\t") for line in text.splitlines()]
    chosen = [lines[0].index(name) for name in head.split("\t")]
    return "\n".join("\t".join(line[n] for n in chosen) for line in lines) + "\n"


def load(group, target_name):
    """Read a table back: {(program, start, path): {(mode, wait): list of cycles}}."""
    lines = (RESULTS / group / f"{target_name}.tsv").read_text().splitlines()
    settings = [(s.rsplit(".", 1)[0], int(s.rsplit(".", 1)[1])) for s in lines[0].split("\t")[3:]]
    out = {}
    for line in lines[1:]:
        program, start, path, *values = line.split("\t")
        out[program, int(start), int(path)] = {
            s: [int(x) for x in value.split(",")] for s, value in zip(settings, values)}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--groups", nargs="+", default=list(programs.GROUPS), choices=programs.GROUPS)
    parser.add_argument("--targets", nargs="+", default=list(cores.TARGETS), choices=cores.TARGETS)
    parser.add_argument("--waits", nargs="+", type=int, choices=WAITS, help="with --check: only these memory speeds")
    parser.add_argument("--workers", type=int, default=os.cpu_count(), help="simulators that run at the same time")
    parser.add_argument("--check", action="store_true", help="compare with the committed tables, write nothing")
    parser.add_argument("--seed", type=int, default=0, help="start every register at a random value")
    options = parser.parse_args()
    if not options.check and (options.seed or options.waits):
        parser.error("a table is written for all its memory speeds and with registers that start at zero, so add --check")
    status = 0
    for group in options.groups:
        waits = [w for w in WAITS_OF[group] if not options.waits or w in options.waits]
        if not waits:
            print(f"{group}: skipped, it is measured only while memory answers at once")
            continue
        targets = [t for t in options.targets if is_measured(group, t)]
        if not targets:
            print(f"{group}: skipped, it is not measured on {' and '.join(options.targets)}")
        (RESULTS / group).mkdir(parents=True, exist_ok=True)
        for target in targets:
            speeds = [w for w in waits if w in cores.TARGETS[target].waits]
            if not speeds:
                print(f"{group} on {target}: skipped, it is not measured at this speed")
                continue
            text = table(group, target, speeds, options.workers, options.seed)
            path = RESULTS / group / f"{target}.tsv"
            if not options.check:
                path.write_text(text)
                print(f"{group} on {target}: written", flush=True)
            else:
                same = with_columns(path.read_text(), text.split("\n", 1)[0]) == text
                status |= not same
                print(f"{group} on {target}: {'identical' if same else 'DIFFERENT'}", flush=True)
    return status


if __name__ == "__main__":
    sys.exit(main())
