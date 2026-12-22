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

from . import assembly, cores, isa, measure, pairs, predict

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


# ---------------------------------------------------------------- why

def skipped_by_secret_branches(cell):
    """The instructions that each branch on the secret jumps over. None for a branch backwards."""
    code = isa.Machine(cell.program.code[cell.start].segments)
    out = {}
    for path in cell.paths:
        for step in path.steps:
            branch = step.instruction
            if not (step.secret and branch.kind == "branch"):
                continue
            address, target, skipped = branch.end, branch.address + branch.imm, []
            while address < target:
                skipped.append(code.fetch(address))
                address = skipped[-1].end
            out[branch.address] = skipped if target > branch.address else None
    return out


def builds_and_functions_by_word():
    """The main result counted in builds and in functions instead of machine codes."""
    out = {}
    for cell in cells("corpus"):
        if cell.start == 0 and len(cell.paths) > 1:
            entry = out.setdefault(word(*(difference("corpus", MAIN, cell, mode, 0) for mode in ("off", "on"))), ([], set()))
            entry[0].extend(cell.program.builds)
            entry[1].add(cell.program.function)
    return {name: {"builds": len(builds), "functions": len(functions)} for name, (builds, functions) in out.items()}


def exposed_codes_by_branches():
    """The exposed codes by the number of branches on the secret that one run executes: how many codes
    there are, and which differences they have with the mode on."""
    out = {}
    for cell in cells("corpus"):
        if cell.start == 0 and len(cell.paths) > 1:
            off, on = (difference("corpus", MAIN, cell, mode, 0) for mode in ("off", "on"))
            if word(off, on) == "exposed":
                (branches,) = {len(pairs.secret_branches(path)) for path in cell.paths}
                entry = out.setdefault(str(branches), {"codes": 0, "differences": []})
                entry["codes"] += 1
                entry["differences"] = sorted({*entry["differences"], on})
    return out


def is_move(instruction):
    """mv is an addition of zero, c.mv one with the register that always holds zero."""
    return (instruction.name == "add" and instruction.rs1 == 0) or (
        instruction.name == "addi" and instruction.rs1 != 0 and instruction.imm == 0)


def codes_that_skip_one_instruction():
    """For each word of the main result: all codes, those in which every branch on the secret jumps
    over exactly one instruction, and those in which this instruction is a move."""
    out = {}
    for cell in cells("corpus"):
        if cell.start == 0 and len(cell.paths) > 1:
            entry = out.setdefault(word(*(difference("corpus", MAIN, cell, mode, 0) for mode in ("off", "on"))),
                                   {"codes": 0, "one instruction": 0, "one move": 0})
            skipped = skipped_by_secret_branches(cell).values()
            single = all(s is not None and len(s) == 1 for s in skipped)
            entry["codes"] += 1
            entry["one instruction"] += single
            entry["one move"] += single and all(is_move(s[0]) for s in skipped)
    return out


def differences_of_partial_fetches():
    """How many differences are not a multiple of the time of a fetch, by extra cycles per fetch.
    All targets without an instruction cache."""
    out = {}
    for wait in measure.WAITS[1:]:
        found = [difference("corpus", target, cell, mode, wait, call)
                 for target, settings in cores.TARGETS.items() if not target.endswith("-cache")
                 for mode in settings.modes for call in calls_of(target)
                 for cell in cells("corpus") if len(cell.paths) > 1]
        out[str(wait)] = [sum(d % (1 + wait) != 0 for d in found), len(found)]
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


def start_numbers(rows, target, wait):
    """For the codes that can begin at 0 and at 2 modulo 4: how much the start address matters."""
    by_start = {(r[3], r[4]): r for r in rows[1:] if r[0] == target and r[1] == wait}
    both = [(by_start[program, 0], r) for (program, start), r in by_start.items() if start == 2]
    return {"codes": len(both),
            "other differences": sum(a[5:7] != b[5:7] for a, b in both),
            "mode on, differ at one start only": sum((a[6] != 0) != (b[6] != 0) for a, b in both)}


def warm_cache_numbers(rows):
    """In how many cells the second call with a cache has the differences of the main setting."""
    def of(target, wait, call):
        return {(r[3], r[4]): r[5:7] for r in rows[1:] if r[:3] == (target, wait, call)}
    main = of(MAIN, 0, "any")
    return {str(wait): sum(found == main[key] for key, found in of(f"{MAIN}-cache", wait, 2).items())
            for wait in measure.WAITS}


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
        "main result in builds and functions": builds_and_functions_by_word(),
        "exposed codes by executed branches on the secret": exposed_codes_by_branches(),
        "all cells by setting": {f"{t}, {w} wait states, call {c}": words_of(differences_table, t, w, c)
                                 for t, w, c in settings},
        "start 0 by setting": {f"{t}, {w} wait states, call {c}": words_of(differences_table, t, w, c, start=0)
                               for t, w, c in settings},
        "cells with the differences of the main setting, warm cache": warm_cache_numbers(differences_table),
        "start address": {f"{target}, {wait} wait states": start_numbers(differences_table, target, wait)
                          for target in ("ibex-opentitan", "cv32e40s") for wait in measure.WAITS},
        "codes whose branches skip": codes_that_skip_one_instruction(),
        "differences that are no whole number of fetches": differences_of_partial_fetches(),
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
