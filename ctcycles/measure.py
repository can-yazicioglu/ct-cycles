"""Measure groups of programs on every target, in every mode and with every memory speed.

For each group and target this writes one table to results/. A row is one path of one program,
that is one sequence of executed instructions, and a cell holds the cycles that this path takes.
Before a count is written, three things are checked: every run gave the right outputs, the core
retired exactly the path of the functional model, and all inputs with the same path took the same
number of cycles. The last one does not hold for the groups `control` and `operand`, which have
instructions that take longer for some operands.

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


class Path(NamedTuple):
    """One sequence of executed instructions of a program, with the inputs that lead to it."""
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
    """One run for each input of a cell, as the inputs of its calls. The first call finds the core as after a reset. With a
    cache, rounds of calls follow in which every path has its turn, so that the cache is warm and holds what the other
    secrets have left. Then the same input comes back twice."""
    target, inputs = cores.TARGETS[target_name], cell.function.inputs
    if not target.cache:
        return bench.repeat(inputs, target_name)
    by_name = {case.name: case for case in inputs}
    runs = []
    for path in cell.paths:
        others = tuple(by_name[other.inputs[0]] for other in cell.paths if other is not path)
        for name in path.inputs:
            runs.append((by_name[name], *others) * (target.calls - 2) + (by_name[name],) * 2)
    return runs


def counts(cells, outcomes, remembers):
    """Cycles by (program, start, path): of the first and the last call if the target remembers earlier
    calls, else one number. Several values mean that inputs with the same path took different times."""
    by_name = {(c.program.name, c.start): (c, {i: p for p in c.paths for i in p.inputs}) for c in cells}
    hashes = {}
    out = {}
    for o in outcomes:
        cell, path_by_input = by_name[o.program, o.start]
        path = path_by_input[o.input]
        key = o.program, o.start, path.number
        if key not in hashes:
            hashes[key] = bench.path_hash(s.instruction.address for s in path.steps)
        first, *last_two = o.calls[0], *o.calls[-2:]
        for call in (first, *last_two):
            if (call.path_hash, call.instructions) != (hashes[key], len(path.steps)):
                raise WrongPath(f"{key} {o.input}: the core did not follow the path of the model")
        first, before, last = (call.cycles for call in (first, *last_two))
        if before != last:
            raise WrongPath(f"{key} {o.input}: the last two calls take {before} and {last} cycles")
        out.setdefault(key, set()).add((first, last) if remembers else (last,))
    return out


def text_of(values):
    return ",".join("/".join(map(str, v)) for v in sorted(values))


def refuse_two_times(counted):
    """Fail if inputs with the same path took different times."""
    for key, values in counted.items():
        if len(values) > 1:
            raise WrongPath(f"{key}: inputs with the same path took {text_of(values)} cycles")


def measure(cells, target_name, waits, workers, seed=0):
    """Run these programs on one target. Returns {(mode, wait): counts by program, start and path}."""
    target = cores.TARGETS[target_name]
    cores.build(target.model)
    settings = [(mode, wait) for mode in target.modes for wait in waits]
    simple = [(c.program, c.start, runs_of(c, target_name)) for c in cells]
    with ThreadPoolExecutor(workers) as pool:
        outcomes = pool.map(lambda s: bench.run(target_name, *s, simple, seed), settings)
        return {s: counts(cells, o, target.remembers) for s, o in zip(settings, outcomes)}


def is_measured(group, target_name):
    only = cores.TARGETS[target_name].only
    return not only or group in only


def table(group, target_name, waits, workers, seed=0):
    cells = [c for c in cells_of(group)
             if cores.TARGETS[target_name].misaligned_loads or c.program.name != "control.misaligned-load"]
    columns = measure(cells, target_name, waits, workers, seed)
    if group not in ("control", "operand"):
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
            s: [tuple(int(x) for x in v.split("/")) for v in value.split(",")]
            for s, value in zip(settings, values)}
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
        parser.error("the committed tables hold every memory speed and start from zero, so add --check")
    status = 0
    for group in options.groups:
        waits = [w for w in WAITS_OF[group] if not options.waits or w in options.waits]
        if not waits:
            print(f"{group}: skipped, it is measured only while memory answers at once")
            continue
        (RESULTS / group).mkdir(parents=True, exist_ok=True)
        for target in (t for t in options.targets if is_measured(group, t)):
            text = table(group, target, waits, options.workers, options.seed)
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
