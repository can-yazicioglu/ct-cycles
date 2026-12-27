"""Turn the measured cycles into the numbers of the README and of docs/.

Writes four files in results/:
  verdicts.tsv     Does a secret change the path, and does it change the cycles? Per target and setting.
  differences.tsv  For every code that branches on a secret: its difference with the mode off and on.
  repairs.tsv      For every build that branches: what a repair does to it, in cycles and bytes.
  summary.json     Numbers and lists by name, many of them used in the text.

Usage: python3 -m ctcycles.report [--check]
"""
import argparse
import json
import statistics
import sys
from collections import Counter
from functools import cache
from itertools import permutations

from . import assembly, cores, isa, measure, pairs, predict, programs

MAIN = "ibex-opentitan"  # the target of the main result: cache off, memory without wait states
WITH_MODE = [name for name, target in cores.TARGETS.items() if len(target.modes) == 2]
MEASURED = [(target, wait) for target in WITH_MODE for wait in cores.TARGETS[target].waits]
# While memory answers at once, overlapping fetches are the same setting as one fetch at a time, so it counts once.
SETTINGS = [setting for setting in MEASURED if setting != ("ibex-opentitan-overlap", 0)]


@cache
def cells(group):
    return measure.cells_of(group)


@cache
def measured(group, target):
    return measure.load(group, target)


def counts(group, target, cell, mode, wait):
    """The cycles of one cell by path, in the order of its paths."""
    table = measured(group, target)
    values = [table[cell.program.name, cell.start, path.number][mode, wait] for path in cell.paths]
    assert all(len(v) == 1 for v in values)  # the operand and control programs break this, no other does
    return [v[0] for v in values]


def differs(group, target, cell, mode, wait):
    """Whether any two secrets give different counts."""
    return len(set(counts(group, target, cell, mode, wait))) > 1


def branching(start):
    """The codes of the corpus that branch on a secret, at one start address."""
    return [cell for cell in cells("corpus") if len(cell.paths) > 1 and cell.start == start]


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


def difference(group, target, cell, mode, wait):
    pair = pairs.pair_of(cell)
    by_path = counts(group, target, cell, mode, wait)
    return by_path[pair.falls_through.number] - by_path[pair.jumps.number]


def differences():
    rows = [("target", "wait", "program", "start", "off", "on", "word")]
    for target, wait in MEASURED:
        for cell in cells("corpus"):
            if len(cell.paths) > 1:
                off, on = (difference("corpus", target, cell, mode, wait) for mode in ("off", "on"))
                rows.append((target, wait, cell.program.name, cell.start, off, on, word(off, on)))
    return rows


# ---------------------------------------------------------------- path against cycles

def verdicts():
    """All cells of the corpus, by whether the path and the cycles depend on the secret."""
    rows = [("target", "mode", "wait", "path and cycles", "only path", "only cycles", "neither")]
    for target, settings in cores.TARGETS.items():
        table = measured("corpus", target)
        for mode in settings.modes:
            for wait in settings.waits:
                found = Counter()
                for cell in cells("corpus"):
                    cycles = {value for path in cell.paths
                              for value in table[cell.program.name, cell.start, path.number][mode, wait]}
                    found[len(cell.paths) > 1, len(cycles) > 1] += 1
                rows.append((target, mode, wait, found[True, True],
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
            new = found[(*build, name, start)]
            off, on = (counts(new.program.group, MAIN, new, mode, 0) for mode in ("off", "on"))
            rows.append((*build, name, start, len(new.paths), new.program.size, max(off), max(on),
                         int(len(set(off)) > 1), int(len(set(on)) > 1)))
    return rows


def repair_numbers(rows, start):
    """For each variant: how many builds it covers, what is left, and its price against the plain build."""
    table = {tuple(row[:4]): row[5:] for row in rows[1:] if row[4] == start}
    out = {}
    for variant in ("plain", *BARRIERS, *REWRITES):
        chosen = [(table[key], table[(*key[:3], "plain")]) for key in table if key[3] == variant]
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
    """For every target that runs the operand programs, in every mode: the instructions with more than one count, as
    {name: [least, most, how many different ones]}. At start 0."""
    out = {}
    for target, settings in cores.TARGETS.items():
        for mode in settings.modes if measure.is_measured("operand", target) else ():
            varying = {}
            for cell in cells("operand"):
                if cell.start != 0:
                    continue
                table = measured("operand", target)
                cycles = {value for path in cell.paths for value in table[cell.program.name, 0, path.number][mode, 0]}
                if len(cycles) > 1:
                    varying[cell.program.name.removeprefix("operand.")] = [min(cycles), max(cycles), len(cycles)]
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


def main_words():
    """The codes that branch on a secret, each with what the mode does to it in the main setting and
    with its difference when the mode is on."""
    for cell in branching(0):
        off, on = (difference("corpus", MAIN, cell, mode, 0) for mode in ("off", "on"))
        yield cell, word(off, on), on


def builds_and_functions_by_word():
    """The main result counted in builds and in functions instead of machine codes."""
    out = {}
    for cell, name, _ in main_words():
        builds, functions = out.setdefault(name, ([], set()))
        builds.extend(cell.program.builds)
        functions.add(cell.program.function)
    return {name: {"builds": len(builds), "functions": len(functions)} for name, (builds, functions) in out.items()}


def exposed_codes_by_branches():
    """The exposed codes by the number of branches on the secret that one run executes: how many codes
    there are, and which differences they have with the mode on."""
    out = {}
    for cell, name, on in main_words():
        if name == "exposed":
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
    for cell, name, _ in main_words():
        entry = out.setdefault(name, {"codes": 0, "one instruction": 0, "one move": 0})
        skipped = skipped_by_secret_branches(cell).values()
        single = all(s is not None and len(s) == 1 for s in skipped)
        entry["codes"] += 1
        entry["one instruction"] += single
        entry["one move"] += single and all(is_move(s[0]) for s in skipped)
    return out


def codes_with_different_numbers_of_instructions():
    """In how many branching codes the number of executed instructions depends on the secret, by what the mode does to the code
    in the main setting."""
    out = {}
    for cell, name, _ in main_words():
        entry = out.setdefault(name, {"codes": 0, "numbers differ": 0})
        entry["codes"] += 1
        entry["numbers differ"] += len({len(path.steps) for path in cell.paths}) > 1
    return out


def codes_that_choose_addresses():
    """The branching codes in which the sequence of data addresses depends on the secret, too."""
    chosen = [cell for cell in branching(0)
              if len({tuple(s.data for s in path.steps if s.data is not None) for path in cell.paths}) > 1]
    return {"codes": len(chosen), "builds": sum(len(cell.program.builds) for cell in chosen)}


def differences_of_partial_fetches():
    """How many differences are not a multiple of the time of a fetch, by extra cycles per fetch. All
    targets without a cache on which fetches do not overlap."""
    out = {}
    for wait in measure.WAITS[1:]:
        found = [difference("corpus", target, cell, mode, wait)
                 for target, settings in cores.TARGETS.items() if not (settings.overlap or settings.warm_up)
                 for mode in settings.modes for cell in cells("corpus") if len(cell.paths) > 1]
        out[str(wait)] = [sum(d % (1 + wait) != 0 for d in found), len(found)]
    return out


# ---------------------------------------------------------------- the summary

def codes_that_differ(chosen, target, wait):
    """In how many of the chosen codes the time depends on the secret, with the mode off and on, and
    in how many the mode exposes or hides that."""
    found = Counter(tuple(differs("corpus", target, cell, mode, wait) for mode in ("off", "on"))
                    for cell in chosen)
    return {"codes": len(chosen), "differ off": found[True, False] + found[True, True],
            "differ on": found[False, True] + found[True, True], "exposed": found[False, True],
            "hidden": found[True, False], "both": found[True, True], "none": found[False, False]}


def main_result_by_compiler():
    """The main result for each compiler on its own. A code that two of them make counts for both."""
    out = {}
    makers = {cell.program.name: {build.compiler for build in cell.program.builds} for cell in branching(0)}
    for compiler in sorted(set().union(*makers.values())):
        chosen = [cell for cell in branching(0) if compiler in makers[cell.program.name]]
        out[compiler] = {**codes_that_differ(chosen, MAIN, 0),
                         "of no other compiler": sum(makers[cell.program.name] == {compiler} for cell in chosen),
                         "functions": len({cell.program.function for cell in chosen})}
    return out


def main_result_elsewhere():
    """What the codes that the mode exposes in the main setting do in every setting, and the same for those that it hides. At
    start 0."""
    chosen = {word: [cell for cell, name, _ in main_words() if name == word] for word in ("exposed", "hidden")}
    return {f"{target}, {wait} wait states": {f"the {word}": codes_that_differ(chosen[word], target, wait) for word in chosen}
            for target, wait in MEASURED}


def way_of_the_mode(chosen):
    """Which way the mode moves the difference of these cells, over all settings of the cores with a mode. "up" means that
    the difference grows, with its sign."""
    moves = {(target, wait, cell.program.name): difference("corpus", target, cell, "on", wait)
             - difference("corpus", target, cell, "off", wait)
             for target, wait in SETTINGS for cell in chosen}
    return {"codes": len(chosen), "settings": len(SETTINGS),
            "up": sum(move > 0 for move in moves.values()), "nowhere": sum(move == 0 for move in moves.values()),
            "down": sum(move < 0 for move in moves.values()),
            "codes that never move": len(chosen) - len({name for (_, _, name), move in moves.items() if move})}


def way_in_random_programs():
    """The same question for every two paths of a random program on which a different number of branches falls through. There
    the mode moves some differences the other way. Gives the most such pairs in one setting."""
    chosen = [(cell, one, other) for cell in cells("random") for one, other in permutations(cell.paths, 2)
              if pairs.not_taken(one) > pairs.not_taken(other)]
    down = Counter()
    for target in WITH_MODE:
        for wait in measure.WAITS if measure.is_measured("random", target) else ():
            for cell, one, other in chosen:
                off, on = (counts("random", target, cell, mode, wait) for mode in ("off", "on"))
                price = [after - before for before, after in zip(off, on)]
                down[target, wait] += price[one.number] < price[other.number]
    return {"pairs of paths": len(chosen), "settings": len(down), "down at most": max(down.values())}


def warm_cache():
    """How many counts of the corpus are with a warm cache the same as in the main setting, by extra cycles per fetch."""
    target = "ibex-opentitan-warm-cache"
    main, warm = measured("corpus", MAIN), measured("corpus", target)
    keys = [(key, mode) for key in main for mode in ("off", "on")]
    return {"counts": len(keys), "as in the main setting": {
        str(wait): sum(warm[key][mode, wait] == main[key][mode, 0] for key, mode in keys) for wait in cores.TARGETS[target].waits}}


def faster_paths(target, wait):
    """In how many codes the path on which the branch falls through is the faster one with the mode off, and in how many
    the mode turns the difference round. At start 0."""
    pairs_of_differences = [tuple(difference("corpus", target, cell, mode, wait) for mode in ("off", "on"))
                            for cell in branching(0)]
    return {"falls through faster": sum(off < 0 for off, _ in pairs_of_differences),
            "turned": sum(word(*both) == "turned" for both in pairs_of_differences)}


def main_result_by_function():
    """The main result for each function that branches on a secret, the one with the most builds in front."""
    chosen = {}
    for cell in branching(0):
        chosen.setdefault(cell.program.function, []).append(cell)
    out = {name: {"builds": sum(len(cell.program.builds) for cell in found), **codes_that_differ(found, MAIN, 0)}
           for name, found in chosen.items()}
    return dict(sorted(out.items(), key=lambda item: (-item[1]["builds"], -item[1]["codes"], item[0])))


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


def other_start(target, wait):
    """What changes for the codes that branch on a secret if they begin at 2 modulo 4 instead of 0."""
    both = list(zip(branching(0), branching(2)))
    assert all(a.program.name == b.program.name for a, b in both)

    def off_and_on(cell):
        return [difference("corpus", target, cell, mode, wait) for mode in ("off", "on")]

    return {"other differences": sum(off_and_on(a) != off_and_on(b) for a, b in both),
            "mode on, differ at one start only": [a.program.name for a, b in both if
                differs("corpus", target, a, "on", wait) != differs("corpus", target, b, "on", wait)]}


def barrier_with_slower_memory():
    """The builds of ct_add128 with an empty barrier: in how many the time depends on the secret, with
    the mode off and on, by extra cycles per fetch. At start 0."""
    chosen = [(cell, sum(build.variant == "asm_barrier" for build in cell.program.builds))
              for cell in cells("barrier") if cell.program.function == "ct_add128" and cell.start == 0]
    return {str(wait): [sum(builds for cell, builds in chosen if differs("barrier", MAIN, cell, mode, wait))
                        for mode in ("off", "on")] for wait in measure.WAITS}


def equal_arms():
    """Two arms with the same instructions: in how many cases both paths take the same time. A case is
    a program at one memory speed. "alike" are the programs whose arms begin at the same address modulo
    8 and have the same words after them, "aligned" the others with the same address modulo 4."""
    out = {}
    for target in (t for t in WITH_MODE if measure.is_measured("arms", t)):
        entry = out.setdefault(target, {})
        for cell in cells("arms"):
            first, second, *alike = cell.program.name.split(".")[2:]
            aligned = (int(first) - int(second)) % 4 == 0
            place = "alike" if alike else "aligned" if aligned else "elsewhere"
            for wait in measure.WAITS:
                found = entry.setdefault(f"{place}, {'slower memory' if wait else 'memory at once'}",
                                         {"cases": 0, "off": 0, "on": 0})
                found["cases"] += 1
                for mode in ("off", "on"):
                    found[mode] += not differs("arms", target, cell, mode, wait)
    return out


def summary(repairs_table):
    plain = [cell.program for cell in cells("corpus") if cell.start == 0]
    branches = [cell.program for cell in branching(0)]
    first = {code for cell in cells("corpus") for code in cell.program.code.values()}
    unseen = [cell for cell in cells("barrier") if cell.program.code[cell.start] not in first]
    return {
        "builds": sum(len(p.builds) for p in plain),
        "machine codes": len(plain),
        "cells": len(cells("corpus")),
        "builds that branch on a secret": sum(len(p.builds) for p in branches),
        "object files that branch on a secret": len({o for p in branches for o in p.objects}),
        "machine codes that branch on a secret": len(branches),
        "cells that branch on a secret": sum(len(cell.paths) > 1 for cell in cells("corpus")),
        "functions that branch on a secret": len({p.function for p in branches}),
        "functions": len({p.function for p in plain}),
        "main result": codes_that_differ(branching(0), MAIN, 0),
        "main result in builds and functions": builds_and_functions_by_word(),
        "main result by compiler": main_result_by_compiler(),
        "main result by function": main_result_by_function(),
        "exposed codes by executed branches on the secret": exposed_codes_by_branches(),
        "main result elsewhere": main_result_elsewhere(),
        "branching codes whose number of instructions depends on the secret": codes_with_different_numbers_of_instructions(),
        "branching codes whose data addresses depend on the secret": codes_that_choose_addresses(),
        **{f"start {start} by setting": {f"{target}, {wait} wait states": codes_that_differ(branching(start), target, wait)
                                         for target, wait in MEASURED} for start in programs.STARTS},
        "way of the mode": {"start 0": way_of_the_mode(branching(0)),
                            "start 2": way_of_the_mode(branching(2)),
                            "random programs": way_in_random_programs()},
        "faster path by setting": {f"{target}, {wait} wait states": faster_paths(target, wait) for target, wait in MEASURED},
        "counts with a warm cache": warm_cache(),
        "start 2 against start 0": {f"{target}, {wait} wait states": other_start(target, wait) for target, wait in SETTINGS},
        "equal arms": equal_arms(),
        "codes whose branches skip": codes_that_skip_one_instruction(),
        "differences that are no whole number of fetches": differences_of_partial_fetches(),
        "barrier cells": len(cells("barrier")),
        "barrier cells that the corpus does not have": len(unseen),
        "predictions": prediction_numbers(),
        "repairs, start 0": repair_numbers(repairs_table, 0),
        "repairs, start 2": repair_numbers(repairs_table, 2),
        "ct_add128 with a barrier, by extra cycles per fetch": barrier_with_slower_memory(),
        "operand pairs": len(assembly.operand_pairs()),
        "instructions tried": len({cell.program.name for cell in cells("operand")}),
        "instructions with more than one count": instructions(),
    }


def files():
    repairs_table = repairs()
    tables = {"verdicts.tsv": verdicts(), "differences.tsv": differences(), "repairs.tsv": repairs_table}
    out = {name: "\n".join("\t".join(map(str, row)) for row in rows) + "\n" for name, rows in tables.items()}
    out["summary.json"] = json.dumps(summary(repairs_table), indent=1) + "\n"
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
