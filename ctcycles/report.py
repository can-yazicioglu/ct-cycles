"""Turn the measured cycles into the numbers of the README and of docs/.

Writes four files in results/:
  verdicts.tsv     Does a secret change the path, and does it change the cycles? Per target and setting.
  differences.tsv  For every code that branches on a secret: its difference with the mode off and on.
  repairs.tsv      For every build that branches: what a repair does to it, in cycles and bytes.
  summary.json     Single numbers, by name. docs/claims.md says where each of them is used.

Usage: python3 -m ctcycles.report [--check]
"""
import argparse
import json
import statistics
import sys
from collections import Counter
from functools import cache

from . import assembly, cores, measure, pairs, predict

MAIN = "ibex-opentitan"  # the target of the main result: cache off, memory without wait states
WITH_MODE = [name for name, target in cores.TARGETS.items() if len(target.modes) == 2]


@cache
def cells(group):
    return measure.cells_of(group)


@cache
def measured(group, target):
    return measure.load(group, target)


def calls_of(target):
    """The calls worth a row of their own: both if the core remembers the first one."""
    return (0, 1) if cores.TARGETS[target].remembers else (-1,)


def counts(group, target, cell, mode, wait, call):
    """The cycles of one cell by path, in the order of its paths."""
    table = measured(group, target)
    values = [table[cell.program.name, cell.start, path.number][mode, wait] for path in cell.paths]
    assert all(len(v) == 1 for v in values)  # the operand and control programs break this, no other does
    return [v[0][call] for v in values]


# ---------------------------------------------------------------- one word for a pair of differences

def word(off, on):
    """What switching the mode on does to a difference."""
    if off == on:
        return "none" if off == 0 else "same"
    if off == 0:
        return "exposed"
    if on == 0:
        return "hidden"
    if (off < 0) != (on < 0):
        return "turned"
    return "larger" if abs(on) > abs(off) else "smaller"


def difference(group, target, cell, mode, wait, call=-1):
    pair = pairs.pair_of(cell)
    by_path = counts(group, target, cell, mode, wait, call)
    return by_path[pair.falls_through.number] - by_path[pair.jumps.number]


def differences():
    rows = [("target", "wait", "call", "program", "start", "off", "on", "word")]
    for target in WITH_MODE:
        for wait in measure.WAITS:
            for call in calls_of(target):
                for cell in cells("corpus"):
                    if len(cell.paths) > 1:
                        off, on = (difference("corpus", target, cell, mode, wait, call) for mode in ("off", "on"))
                        rows.append((target, wait, "any" if call < 0 else call + 1, cell.program.name, cell.start,
                                     off, on, word(off, on)))
    return rows


# ---------------------------------------------------------------- path against cycles

def verdicts():
    """All cells of the corpus, by whether the path and the cycles depend on the secret."""
    rows = [("target", "mode", "wait", "call", "path and cycles", "only path", "only cycles", "neither")]
    for target, settings in cores.TARGETS.items():
        for mode in settings.modes:
            for wait in measure.WAITS:
                for call in calls_of(target):
                    found = Counter()
                    for cell in cells("corpus"):
                        table = measured("corpus", target)
                        cycles = {value[call] for path in cell.paths
                                  for value in table[cell.program.name, cell.start, path.number][mode, wait]}
                        found[len(cell.paths) > 1, len(cycles) > 1] += 1
                    rows.append((target, mode, wait, "any" if call < 0 else call + 1, found[True, True],
                                 found[True, False], found[False, True], found[False, False]))
    return rows


# ---------------------------------------------------------------- repairs

BARRIERS = ("asm_barrier", "asm_volatile_barrier", "volatile_barrier")
REWRITES = ("barrier_before", "logic", "halves")  # of ct_add128 only


def repairs():
    """What each repair does to every build that branches on a secret, on the main target."""
    found = {(cell.program.function, build.compiler, build.level, build.variant, cell.start): cell
             for group in ("corpus", "barrier", "repair") for cell in cells(group)
             for build in cell.program.builds}
    rows = [("function", "compiler", "level", "variant", "start", "paths", "bytes", "slowest off", "slowest on",
             "differs off", "differs on")]
    for (*build, variant, start), cell in found.items():
        if variant != "plain" or len(cell.paths) == 1:
            continue
        for name in ("plain", *BARRIERS, *(REWRITES if build[0] == "ct_add128" else ())):
            new = found[*build, name, start]
            off, on = (counts(new.program.group, MAIN, new, mode, 0, -1) for mode in ("off", "on"))
            rows.append((*build, name, start, len(new.paths), new.program.size, max(off), max(on),
                         int(len(set(off)) > 1), int(len(set(on)) > 1)))
    return rows


def repair_numbers(rows, start):
    """For each variant: how many builds it covers, what is left, and its price against the plain build."""
    table = {tuple(row[:4]): row[5:] for row in rows[1:] if row[4] == start}
    out = {}
    for variant in ("plain", *BARRIERS, *REWRITES):
        chosen = [(table[key], table[*key[:3], "plain"]) for key in table if key[3] == variant]
        cycles = [new[2] - old[2] for new, old in chosen]
        size = [new[1] - old[1] for new, old in chosen]
        out[variant] = {
            "builds": len(chosen), "still branch": sum(new[0] > 1 for new, _ in chosen),
            "differ off": sum(new[4] for new, _ in chosen), "differ on": sum(new[5] for new, _ in chosen),
            "cycles": [min(cycles), statistics.median(cycles), max(cycles)],
            "bytes": [min(size), statistics.median(size), max(size)]}
    return out


# ---------------------------------------------------------------- single instructions

def instructions():
    """For every target and mode: the instructions with more than one count, as {name: [least, most]}.
    The second call at start 0, so that a cache is warm."""
    out = {}
    for target, settings in cores.TARGETS.items():
        for mode in settings.modes:
            varying = {}
            for cell in cells("operand"):
                if cell.start != 0:
                    continue
                table = measured("operand", target)
                cycles = {value[-1] for path in cell.paths
                          for value in table[cell.program.name, 0, path.number][mode, 0]}
                if len(cycles) > 1:
                    varying[cell.program.name.removeprefix("operand.")] = [min(cycles), max(cycles)]
            out[f"{target} {mode}"] = varying
    return out


# ---------------------------------------------------------------- the summary

def words_of(rows, target, wait, call, start=None):
    """How many cells get which word in one setting."""
    chosen = [r for r in rows[1:] if r[0] == target and r[1] == wait and r[2] == call and start in (None, r[4])]
    return {"codes" if start is not None else "cells": len(chosen),
            "differ off": sum(r[5] != 0 for r in chosen), "differ on": sum(r[6] != 0 for r in chosen),
            **Counter(r[7] for r in chosen)}


def prediction_numbers():
    """How many counts each rule predicted and missed, by group of programs."""
    out = {}
    for line in predict.OUTPUT.read_text().splitlines()[1:]:
        name, group, target, _, _, predicted, missed, _ = line.split("\t")
        if name == "costs" and target == "hazard3-default":
            group += " with a branch predictor"
        entry = out.setdefault(f"{name} {group}", [0, 0])
        entry[0] += int(predicted)
        entry[1] += int(missed)
    return out


def summary(differences_table, repairs_table):
    plain = [cell.program for cell in cells("corpus") if cell.start == 0]
    branching = [cell.program for cell in cells("corpus") if cell.start == 0 and len(cell.paths) > 1]
    first = {code for cell in cells("corpus") for code in cell.program.code.values()}
    unseen = [cell for cell in cells("barrier") if cell.program.code[cell.start] not in first]
    settings = [(target, wait, "any" if call < 0 else call + 1)
                for target in WITH_MODE for wait in measure.WAITS for call in calls_of(target)]
    return {
        "builds": sum(len(p.builds) for p in plain),
        "machine codes": len(plain),
        "cells": len(cells("corpus")),
        "paths": sum(len(cell.paths) for cell in cells("corpus")),
        "builds that branch on a secret": sum(len(p.builds) for p in branching),
        "object files that branch on a secret": len({o for p in branching for o in p.objects}),
        "machine codes that branch on a secret": len(branching),
        "cells that branch on a secret": sum(len(cell.paths) > 1 for cell in cells("corpus")),
        "functions that branch on a secret": len({p.function for p in branching}),
        "functions": len({p.function for p in plain}),
        "main result": words_of(differences_table, MAIN, 0, "any", start=0),
        "all cells by setting": {f"{t}, {w} wait states, call {c}": words_of(differences_table, t, w, c)
                                 for t, w, c in settings},
        "start 0 by setting": {f"{t}, {w} wait states, call {c}": words_of(differences_table, t, w, c, start=0)
                               for t, w, c in settings},
        "barrier programs": len({cell.program.name for cell in cells("barrier")}),
        "barrier cells": len(cells("barrier")),
        "barrier cells that the corpus does not have": len(unseen),
        "predictions": prediction_numbers(),
        "repairs, start 0": repair_numbers(repairs_table, 0),
        "repairs, start 2": repair_numbers(repairs_table, 2),
        "operand pairs": len(assembly.operand_pairs()),
        "instructions tried": len({cell.program.name for cell in cells("operand")}),
        "instructions with more than one count": instructions(),
    }


def files():
    differences_table, repairs_table = differences(), repairs()
    tables = {"verdicts.tsv": verdicts(), "differences.tsv": differences_table, "repairs.tsv": repairs_table}
    out = {name: "\n".join("\t".join(map(str, row)) for row in rows) + "\n" for name, rows in tables.items()}
    out["summary.json"] = json.dumps(summary(differences_table, repairs_table), indent=1) + "\n"
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the committed files")
    check = parser.parse_args().check
    status = 0
    for name, text in files().items():
        path = measure.RESULTS / name
        if check:
            same = path.read_text() == text
            status |= not same
            print(f"{name}: {'identical' if same else 'DIFFERENT'}")
        else:
            path.write_text(text)
            print(f"{name}: written")
    return status


if __name__ == "__main__":
    sys.exit(main())
