#!/usr/bin/env python3
"""Compare the README and seven pages in docs/ with the results they speak about.

A claim is a piece of text that has to be in a file, word for word. Most measured numbers in the claims are
filled in from results/, and a sentence with an old one of these is not found any more. Four things are checked:
  1. every claim and every table below is found in its file,
  2. every number in digits in these files, except in code, lies inside a claim or a table, or is in the
     list of names and versions,
  3. every sentence in the text of the README, without the section Layout, lies inside a claim or is in a
     list of a few others, such as the question at the top and what only points to a place,
  4. docs/claims.md is up to date. It lists all claims with the place of their evidence, and this
     script writes it.

Usage: python3 tools/check_claims.py            check
       python3 tools/check_claims.py --write    write docs/claims.md
       python3 tools/check_claims.py --tables   print the tables
"""
import json
import os
import re
import sys
from collections import Counter, defaultdict
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from functools import partial
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ctcycles import assembly, cores, dummies, measure, rule  # noqa: E402
import check_function  # noqa: E402
import plant_faults  # noqa: E402

RESULTS = ROOT / "results"
S = json.loads((RESULTS / "summary.json").read_text())
PROOF, CHECKED = (json.loads((RESULTS / f"{name}.json").read_text()) for name in ("cores", "cores_second"))


class Claim(NamedTuple):
    file: str
    text: str
    evidence: str


def rows(name):
    lines = (RESULTS / name).read_text().splitlines()
    head = lines[0].split("\t")
    return [dict(zip(head, line.split("\t"))) for line in lines[1:]]


def markdown(head, body):
    lines = [head, ["---"] * len(head), *body]
    return "\n".join("| " + " | ".join(map(str, line)) + " |" for line in lines)


# ---------------------------------------------------------------- tables

# The tables have few and narrow columns, because a phone shows no more.

PROVED = {**{f"ibex-opentitan{on}": "Ibex `opentitan`, cache off or on, dummy instructions off or on"
             for on in ("", "-cache", "-dummies", "-cache-and-dummies")}, "cv32e40s": "CV32E40S"}


# The answers of the first proof, and those of the check of its statements in a second way.
NO_DIFFERENCE_POSSIBLE = all(
    not PROOF[name]["a difference is possible"] and not PROOF[name]["the mode can be off"] and PROOF[name]["a branch can go both ways"]
    and CHECKED[name] == {"start": "unsatisfiable", "step": "unsatisfiable", "claim": "unsatisfiable", "not empty": "satisfiable"}
    for name in PROVED)


def proved_cores():
    lines = [(title, f"{PROOF[name]['registers of one copy']:,}", f"{PROOF[name]['registers that may differ']:,}")
             for name, title in PROVED.items()]
    return markdown(["Core, with the mode on", "Registers", "May differ"], dict.fromkeys(lines))  # equal lines stand there once


def runs_of_the_proof(name, *keys):
    """Numbers of the random runs of two copies, for example "3 of 40"."""
    return " of ".join(f"{PROOF[name]['random runs'][key]:,}" for key in keys)


def setting(target, wait, start=0):
    return S[f"start {start} by setting"][f"{target}, {wait} wait states"]


def four_numbers(found):
    """For example 14→25 (14/3)."""
    return "{differ off}→{differ on} ({exposed}/{hidden})".format_map(found)


def grid(columns, start=0):
    """One row for each memory speed, one column for each setting."""
    return markdown(["Extra", *(name for name, _ in columns)],
                    [[wait, *(four_numbers(setting(target, wait, start)) for _, target in columns)] for wait in range(4)])


GRIDS = {
    "Ibex": (("One by one", "ibex-opentitan"), ("Overlap", "ibex-opentitan-overlap")),
    "Ibex with slower data memory": (("Slower data", "ibex-opentitan-slow-data"),),
    "CV32E40S": (("PC hardening", "cv32e40s"), ("Without it", "cv32e40s-unhardened-pc"))}


SPEEDS = ["Extra cycles per fetch", "0", "1", "2", "3"]


def cores_without_a_mode():
    names = {"ibex-small": "Ibex `small`", "hazard3-parameters": "Hazard3 without a branch predictor",
             "hazard3-default": "Hazard3 with a branch predictor"}
    found = {(r["target"], r["wait"]): r["path and cycles"] for r in rows("verdicts.tsv")}
    return markdown(SPEEDS, [[name] + [found[target, str(wait)] for wait in range(4)] for target, name in names.items()])


def least_to_most(values, digits):
    """The least and the most of these numbers, rounded, for example "1.4 to 1.9"."""
    low, high = (Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP) for value in (min(values), max(values)))
    return f"{low}" if low == high else f"{low} to {high}"


*DUMMIES, ARMS_IN_A_ROW = [{key: value if key == "program" else float(value) for key, value in row.items()}
                           for row in rows("dummies.tsv")]
RATES = ("000", "111")  # the most dummy instructions and the fewest
NOT_FOUND = [row for row in DUMMIES if row["more"] == 0]
FOUND = [row for row in DUMMIES if row["more"] and all(row[f"{rate}.mean"] > 4 * row[f"{rate}.error"] for rate in RATES)]


def with_dummies():
    body = []
    for more in sorted({row["more"] for row in DUMMIES}):
        chosen = [row for row in DUMMIES if row["more"] == more]
        means = [least_to_most([row[f"{rate}.mean"] for row in chosen], 1 if rate == "111" or not more else 0) for rate in RATES]
        body.append([int(more), len(chosen), least_to_most([row["on"] for row in chosen], 0), *means])
    return markdown(["More instructions", "Codes", "No dummies", "Highest rate", "Lowest rate"], body)


COMPILERS = {"clang15": "15.0.6", "clang17": "17.0.6", "clang18": "18.1.3", "clang23": "23.1.7"}


def by_compiler():
    return markdown(["clang", "Codes that branch", "Exposed / hidden"],
                    [[COMPILERS[name], found["codes"], f"{found['exposed']}/{found['hidden']}"]
                     for name, found in S["main result by compiler"].items()])


WHAT_IT_DOES = {
    "ct_cmovznz_u64": "copies one of two numbers of four 64-bit words",
    "ct_add128": "adds two 128-bit numbers",
    "ct_sel_and_or": "selects one of two words with a mask",
    "ct_table_scan": "reads one word of a table by reading all of them",
    "ct_csubq": "subtracts a constant if the result is not negative",
    "ct_decompose_wrap": "turns 44 into zero and leaves 0 to 43",
    "ct_ghash_halve": "gives the upper half of a 128-bit number shifted right, with the lost bit worked back in",
    "ct_xts_double": "shifts a 128-bit number left and works the lost bit back in",
    "ct_frommsg_bits": "turns every bit of a message into zero or a constant"}


def by_function():
    return markdown(["Function", "Of 20", "Codes"],
                    [[f"`{name}` {WHAT_IT_DOES[name]}", found["builds"],
                      f"{found['codes']} ({found['exposed']}/{found['hidden']})"]
                     for name, found in S["main result by function"].items()])


def cells_table():
    names = {"ibex-small": "Ibex `small`", "ibex-opentitan": "Ibex `opentitan`", "cv32e40s": "CV32E40S",
             "cv32e40s-unhardened-pc": "CV32E40S without PC hardening",
             "hazard3-parameters": "Hazard3 without a branch predictor"}
    body = [[names[r["target"]] + ("" if r["mode"] == "none" else f", mode {r['mode']}"),
             r["path and cycles"], r["only path"]]
            for r in rows("verdicts.tsv") if r["target"] in names and r["wait"] == "0"]
    return markdown(["Core", "Path and time", "Only the path"], body)


def signed(value):
    return f"{value:+g}" if value else "0"


def spread(least_median_most):
    least, median, most = least_median_most
    return signed(median) if least == most else f"{signed(median)} ({signed(least)} to {signed(most)})"


REPAIR_NAMES = {
    "plain": "none", "asm_barrier": "empty barrier", "asm_volatile_barrier": "empty `volatile` barrier",
    "volatile_barrier": "XOR with a volatile zero", "barrier_before": "`ct_add128`, barrier before the comparison",
    "logic": "`ct_add128`, carry by logic operations", "halves": "`ct_add128`, added in 32-bit halves"}


def effects(names):
    """What a repair does to the branch and to the time."""
    found = S["repairs, start 0"]
    return markdown(["Repair", "Builds that branch", "Builds whose time differs, off→on"], [
        [name, f"{found[variant]['still branch']} of {found[variant]['builds']}",
         "{differ off}→{differ on}".format_map(found[variant])]
        for variant, name in names.items()])


def prices():
    found = S["repairs, start 0"]
    return markdown(["Repair", "Cycles", "Bytes"], [
        [name, spread(found[variant]["cycles"]), spread(found[variant]["bytes"])]
        for variant, name in REPAIR_NAMES.items() if variant != "plain"])


OPERAND_TARGETS = {"ibex-small none": "Ibex `small`", "ibex-opentitan off": "Ibex `opentitan`, mode off",
                   "ibex-opentitan on": "Ibex `opentitan`, mode on", "cv32e40s off": "CV32E40S, mode off",
                   "cv32e40s on": "CV32E40S, mode on", "hazard3-default none": "Hazard3 with a fast multiplier",
                   "hazard3-parameters none": "Hazard3 without one"}


def operands():
    """Instructions with the same range stand together."""
    body = []
    for key, name in OPERAND_TARGETS.items():
        by_range = {}
        for instruction, (least, most, different) in S["instructions with more than one count"][key].items():
            group = "branches" if instruction.startswith(("b", "c.b")) else f"`{instruction}`"
            by_range.setdefault(f"{least} {'or' if different == 2 else 'to'} {most}", []).append(group)
        text = ", ".join(f"{' '.join(dict.fromkeys(names))} {span}" for span, names in by_range.items())
        body.append([name, text or "none"])
    return markdown(["Core", "Instructions with more than one count"], body)


CONTROLS = {
    "branch-to-next": "branch to the next instruction", "equal-arms": "two arms with the same work",
    "padded-for-one": "padded for one cycle more", "padded-for-two": "padded for two cycles more",
    "padded-with-a-branch": "padded with a branch that is always taken"}


def ends_of(values):
    """The least and the most of them."""
    values = list(values)
    return min(values), max(values)


def either(values):
    return " or ".join(map(str, values))


def one(values):
    """The value on which all of them agree."""
    (value,) = set(values)
    return value


def control_difference(target, name, column, starts=("0", "2")):
    """The extra time of the path that falls through, which has to be the same at each of these start addresses. The
    first input is the secret 0, which takes the branch."""
    counts = {(r["start"], r["path"]): int(r[column]) for r in rows(f"control/{target}.tsv")
              if r["program"] == f"control.{name}"}
    return signed(one(counts[start, "1"] - counts[start, "0"] for start in starts))


def controls(core):
    columns = {
        "Ibex": {"ibex-small": ("`small`", ("none.0",)), "ibex-opentitan": ("`opentitan`", ("off.0", "on.0"))},
        "CV32E40S": {"cv32e40s": ("with PC hardening", ("off.0", "on.0")),
                     "cv32e40s-unhardened-pc": ("without it", ("off.0", "on.0"))}}[core]
    return markdown([f"Control on {core}", *(title for title, _ in columns.values())], [
        [text] + ["→".join(control_difference(target, name, c) for c in chosen)
                  for target, (_, chosen) in columns.items()] for name, text in CONTROLS.items()])


COST_ROWS = {"Arithmetic": "alu", "Load": "load", "Next instruction needs the loaded value": "load_use",
             "Store": "store", "Jump": "jump"}
BRANCH_ROWS = {"Ibex `small`": ("ibex-small",), "Ibex `opentitan`": ("ibex-opentitan",), "CV32E40S": ("cv32e40s",),
               "CV32E40S without PC hardening": ("cv32e40s-unhardened-pc",),
               "Hazard3": ("hazard3-parameters", "hazard3-default")}


def other_costs():
    small = rule.COSTS["ibex-small", "none"]
    others = [costs for key, costs in rule.COSTS.items() if key[0] != "ibex-small"]
    show = lambda field, value: signed(value) if field == "load_use" else str(value)  # noqa: E731
    return markdown(["Cycles", "Ibex `small`", "The others"], [
        [name, show(field, getattr(small, field)), show(field, one(getattr(costs, field) for costs in others))]
        for name, field in COST_ROWS.items()])


def branch_costs():
    def cell(targets, field):
        by_mode = [one(getattr(costs, field) for key, costs in rule.COSTS.items() if key[0] in targets and key[1] in modes)
                   for modes in (("none", "off"), ("none", "on"))]
        has_a_mode = any((target, "on") in rule.COSTS for target in targets)
        return f"{by_mode[0]}→{by_mode[1]}" if has_a_mode else str(by_mode[0])
    return markdown(["Cost of a branch", "Taken", "Falls through"],
                    [[name, cell(targets, "taken"), cell(targets, "untaken")] for name, targets in BRANCH_ROWS.items()])


def branch_plus_move():
    """The block in the README. The branch comes from the rule, and the move is one instruction. No
    line is longer than 28 characters, because a phone shows no more next to GitHub's copy button."""
    off, on = (rule.COSTS["ibex-opentitan", mode] for mode in ("off", "on"))
    lines = [f"{'mode':15}{'off':7}on"]
    for name, field, move in (("taken", "taken", 0), ("falls through", "untaken", 1)):
        sums = [f"{getattr(costs, field)}+{move}={getattr(costs, field) + move}" for costs in (off, on)]
        lines.append(f"{name:15}{sums[0]:7}{sums[1]}")
    return "\n".join(lines)


# The example of docs/rule.md. Path 0 of this code is the one that takes the branch.
WORKED = {r["path"]: r for r in rows("corpus/ibex-opentitan.tsv") if (r["program"], r["start"]) == ("ct_sel_and_or.clang18-O1", "0")}


def adds_up(mode):
    """The whole call is the store that starts the clock, the call, two instructions, the branch with what follows, and the return."""
    cost = rule.COSTS["ibex-opentitan", mode]
    around = cost.store + 2 * cost.jump + 2 * cost.alu
    return [int(WORKED[path][f"{mode}.0"]) for path in "01"] == [around + cost.taken, around + cost.untaken + cost.alu]


def one_function():
    costs = {mode: rule.COSTS["ibex-opentitan", mode] for mode in ("off", "on")}
    return markdown(
        ["Cycles", "bit 0, taken", "bit 1, falls through"],
        [[f"Branch, mode {mode}", cost.taken, cost.untaken] for mode, cost in costs.items()]
        + [["Second `mv`", "skipped", costs["on"].alu]]
        + [[f"Whole call, mode {mode}", WORKED["0"][f"{mode}.0"], WORKED["1"][f"{mode}.0"]] for mode in costs])


def arms(target, places, speed, field):
    """A number of the summary, added over these places of the two arms."""
    return sum(S["equal arms"][target][f"{place}, {speed}"][field] for place in places)


ARM_ROWS = {
    "Memory at once": None,
    "same modulo 4": (("alike", "aligned"), "memory at once"),
    "others": (("elsewhere",), "memory at once"),
    "Slower memory": None,
    "same modulo 8, same words after": (("alike",), "slower memory"),
    "others, same modulo 4": (("aligned",), "slower memory"),
    "others again": (("elsewhere",), "slower memory")}


def equal_arms():
    """How often the mode hides a branch between equal arms, by where the arms stand."""
    body = []
    for name, chosen in ARM_ROWS.items():
        if chosen is None:
            body.append([f"**{name}**", "", ""])
            continue
        body.append([name.removesuffix(" again"), *(
            f"{arms(target, *chosen, 'on')}/{arms(target, *chosen, 'cases')}"
            for target in ("ibex-opentitan", "cv32e40s"))])
    return markdown(["Place of the arms", "Ibex", "CV32E40S"], body)


PROGRAM_GROUPS = {"corpus": "Corpus", "barrier": "Corpus with value barriers", "repair": "Other ways to write `ct_add128`",
                  "arms": "Two equal arms", "random": "Random programs", "cost": "Single instructions",
                  "operand": "The same on many operands", "sweep": "Sweep", "control": "Controls"}


def wrong(name):
    predicted, missed = S["predictions"][name]
    return f"{missed}/{predicted:,}"


def predictions():
    return markdown(["Programs", "Simple rule", "Replay"],
                    [[text, wrong(f"costs {group}"), wrong(f"fetch {group}")] for group, text in PROGRAM_GROUPS.items()])


def least_and_most(settings, word):
    """How many codes have this word in the settings, for example "0 to 6"."""
    low, high = ends_of(found[word] for found in settings)
    return low if low == high else f"{low} to {high}"


def settings_in_short():
    """The first two rows hold on Ibex, with a warm cache as well, and on CV32E40S with PC hardening. The others are over all
    such settings."""
    fast = [("ibex-opentitan", 0), ("cv32e40s", 0), *(("ibex-opentitan-warm-cache", wait) for wait in range(3))]
    body = [[name, *one((found["exposed"], found["hidden"]) for found in (setting(*place, start) for place in fast))]
            for name, start in (("Fast memory, both cores", 0), ("Fast memory, functions that begin in the middle of a word", 2))]
    body += [[name, *(least_and_most(settings, word) for word in ("exposed", "hidden"))] for name, settings in (
        ("Fast memory, CV32E40S without PC hardening", [setting(UNHARDENED, 0, start) for start in (0, 2)]),
        ("Slower data memory only, Ibex", [setting("ibex-opentitan-slow-data", 0, start) for start in (0, 2)]),
        ("Slower instruction memory, no cache, data memory fast or slower", SLOWER_FETCHES))]
    return markdown(["Setting", "Exposed", "Hidden"], body)


TABLES = {
    ("docs/rule.md", "one function, step by step"): one_function, ("docs/rule.md", "cost of a branch"): branch_costs,
    ("docs/rule.md", "cost of the other instructions"): other_costs, ("docs/rule.md", "place of the arms"): equal_arms,
    ("docs/rule.md", "how well they predict"): predictions,
    ("README.md", "other settings"): settings_in_short, ("README.md", "branch plus move"): branch_plus_move,
    ("README.md", "what removes the difference"): partial(effects, {
        "plain": "none", "asm_barrier": "value barrier in the source", "halves": "`ct_add128` in 32-bit halves"}),
    **{("docs/settings.md", name): partial(grid, columns) for name, columns in GRIDS.items()},
    **{("docs/settings.md", f"{name}, code at 2"): partial(grid, columns, start=2) for name, columns in GRIDS.items()},
    ("docs/settings.md", "cores without a mode"): cores_without_a_mode,
    ("docs/settings.md", "random dummy instructions"): with_dummies,
    ("docs/settings.md", "the functions"): by_function,
    ("docs/settings.md", "the compiler"): by_compiler,
    ("docs/settings.md", "path and time"): cells_table,
    ("docs/repairs.md", "what a repair does"): partial(effects, REPAIR_NAMES),
    ("docs/repairs.md", "what a repair costs"): prices,
    ("docs/promises.md", "what was measured"): operands,
    ("docs/promises.md", "controls on Ibex"): lambda: controls("Ibex"),
    ("docs/promises.md", "controls on CV32E40S"): lambda: controls("CV32E40S"),
    ("docs/proof.md", "the two cores"): proved_cores,
}


# ---------------------------------------------------------------- claims

MAIN, PREDICTED = S["main result"], S["predictions"]
ADDRESSES = S["branching codes whose data addresses depend on the secret"]
LENGTHS = S["branching codes whose number of instructions depends on the secret"]
WITH_BARRIER = S["ct_add128 with a barrier, by extra cycles per fetch"]
REPAIRED, REPAIRED_AT_2 = S["repairs, start 0"], S["repairs, start 2"]
# What each rule predicted of the programs that were not used to complete it, see docs/rule.md.
UNSEEN = {name: [PREDICTED[f"{name} {group}"] for group in ("barrier", "repair", "arms", "random")]
          for name in ("costs", "fetch")}
ALL_OF_UNSEEN = "all" if not any(missed for found in UNSEEN.values() for _, missed in found) else "NOT ALL"
WITH_PREDICTOR = [sum(PREDICTED[f"costs {group} with a branch predictor"][n] for group in ("barrier", "repair", "arms", "random"))
                  for n in range(2)]
NUMBERS = "results/summary.json"
UNHARDENED = "cv32e40s-unhardened-pc"
# Overlapping fetches with fast memory are the same setting as one fetch at a time.
SETTINGS = [found for name, found in S["start 0 by setting"].items() if name != "ibex-opentitan-overlap, 0 wait states"]
WAY = S["way of the mode"]["start 0"]
# The codes that never move have the same difference in both states, and it is zero.
ALWAYS_UP = (WAY["settings"] == len(SETTINGS) and WAY["up"] == len(SETTINGS) * (WAY["codes"] - WAY["codes that never move"])
             and not any(int(r["off"]) for r in rows("differences.tsv") if r["start"] == "0" and r["off"] == r["on"]))
AT_ONCE = S["faster path by setting"]["ibex-opentitan, 0 wait states"]
SLOWER = [found for name, found in S["faster path by setting"].items() if ", 0 wait" not in name and "warm-cache" not in name]
MOSTLY = [found["falls through faster"] for found in SLOWER]
OTHER_START = S["start 2 against start 0"]["ibex-opentitan, 0 wait states"]
# The fewest codes that differ with the mode on, in any setting at 2 modulo 4.
FEWEST_AT_2 = min(found["differ on"] for found in S["start 2 by setting"].values())
AT_BOTH = [found for start in (0, 2) for name, found in S[f"start {start} by setting"].items()
           if name != "ibex-opentitan-overlap, 0 wait states"]
MOST_EXPOSED = MAIN["exposed"] == max(found["exposed"] for found in AT_BOTH)
# The setting in which hiding outweighs exposing the most.
EXTREME = max(AT_BOTH, key=lambda found: found["hidden"] - found["exposed"])
# Slower instruction memory without a cache, on both cores and at both start addresses.
SLOWER_FETCHES = [found for start in (0, 2) for name, found in S[f"start {start} by setting"].items()
                  if ", 0 wait" not in name and "warm-cache" not in name]
# The two differences of every code that branches on a secret, by core, extra cycles per fetch and start address.
DIFFERENCES = defaultdict(dict)
for r in rows("differences.tsv"):
    DIFFERENCES[r["target"], r["wait"], r["start"]][r["program"]] = int(r["off"]), int(r["on"])
FIGURE = DIFFERENCES["ibex-opentitan", "0", "0"]
# How many of the exposed codes of the main result differ with slower instruction memory and no cache although the mode is off, at
# least. Each of them has two paths, so the one difference decides.
STILL_DIFFER = min(sum(found[name][0] != 0 for name, (off, on) in FIGURE.items() if off == 0 != on)
                   for (target, wait, _), found in DIFFERENCES.items() if wait != "0" and "warm-cache" not in target)
# The builds of the exposed codes that still branch on a secret with one of the value barriers.
EXPOSED_BUILDS = {(r["function"], r["compiler"], r["level"]) for r in rows("repairs.tsv")
                  if (r["variant"], r["start"], r["differs off"], r["differs on"]) == ("plain", "0", "0", "1")}
EXPOSED_WITH_BARRIER = [r for r in rows("repairs.tsv") if r["variant"].endswith("_barrier") and int(r["paths"]) > 1
                        and (r["function"], r["compiler"], r["level"]) in EXPOSED_BUILDS]
# How large the differences are in the mean over the codes, with the mode off and with it on.
MEANS = {key: [sum(map(abs, side)) / len(side) for side in zip(*found.values())] for key, found in DIFFERENCES.items()}
LARGER_IN_THE_MEAN = all(on > off for off, on in MEANS.values())
MEANS_BY_FUNCTION = {}  # the same, if every function counts once
for key, found in DIFFERENCES.items():
    of_function = defaultdict(list)
    for name, sides in found.items():
        of_function[name.partition(".")[0]].append(sides)
    means = [[sum(map(abs, side)) / len(side) for side in zip(*sides)] for sides in of_function.values()]
    MEANS_BY_FUNCTION[key] = [sum(side) / len(side) for side in zip(*means)]
SIZES = Counter((abs(on) > abs(off)) - (abs(on) < abs(off)) for off, on in FIGURE.values())  # 1 larger, -1 smaller, 0 as large
# At 2 modulo 4, wherever slower instruction memory serves one fetch at a time and no cache is on.
MORE_HIDDEN_AT_2 = all(setting(target, wait, start=2)["hidden"] > setting(target, wait, start=2)["exposed"] for wait in (1, 2, 3)
                       for target in ("ibex-opentitan", "ibex-opentitan-slow-data", "cv32e40s", UNHARDENED))
# The field that explains the notation. Its four numbers are different.
EXAMPLE = setting("ibex-opentitan", 2)
WARM = S["counts with a warm cache"]
SAME_WHEN_WARM = WARM["as in the main setting"] == {wait: WARM["counts"] for wait in ("0", "1", "2")}
ONE_START_ONLY = OTHER_START["mode on, differ at one start only"]
BARRIER = REPAIRED["asm_barrier"]
# How many builds with a barrier still depend on the secret with the mode on, with slower instruction memory or at 2 modulo 4.
DIFFERS_AGAIN = {on for wait, (_, on) in WITH_BARRIER.items() if wait != "0"} | {
    REPAIRED_AT_2[name]["differ on"] for name in ("asm_barrier", "asm_volatile_barrier", "volatile_barrier")}
SKIPS = S["codes whose branches skip"]["exposed"]
PATHS = Counter(r["program"] for r in rows("corpus/ibex-opentitan.tsv") if r["start"] == "0")
MORE_PATHS = sum(paths > 2 for paths in PATHS.values())
# The largest difference between any two paths of a code in the main setting, with the mode off and on.
COUNTED = defaultdict(list)
for r in rows("corpus/ibex-opentitan.tsv"):
    if r["start"] == "0":
        COUNTED[r["program"]].append((int(r["off.0"]), int(r["on.0"])))
LARGEST = {name: tuple(max(side) - min(side) for side in zip(*counts)) for name, counts in COUNTED.items()}
EXPOSED, HIDDEN = (S["main result in builds and functions"][word] for word in ("exposed", "hidden"))
# The words for a difference in both states say how it changes: larger, smaller, turned round.
IN_BOTH = sum(found["builds"] for word, found in S["main result in builds and functions"].items()
              if word not in ("exposed", "hidden", "none"))
FUNCTIONS = S["main result by function"]
# What a taken branch costs more than one that falls through, with the mode off.
EXTRA = {target: rule.COSTS[target, "off"].taken - rule.COSTS[target, "off"].untaken
         for target in ("ibex-opentitan", "cv32e40s", UNHARDENED)}


def more_if_taken(target):
    """The same for a core without a mode."""
    return rule.COSTS[target, "none"].taken - rule.COSTS[target, "none"].untaken


(_, ONCE), (often, OFTEN) = sorted(S["exposed codes by executed branches on the secret"].items())
OLDEST, *NEWER = S["main result by compiler"].values()
ORIGIN, DECISIONS = rows("origin.tsv"), "decisions in intermediate code"


def ends(word, side):
    """The differences on one side of the figure of the codes with this word, for example "1 or 4"."""
    found = {int(r[side]) for r in rows("differences.tsv") if r["word"] == word and
             (r["target"], r["wait"], r["start"]) == ("ibex-opentitan", "0", "0")}
    return " or ".join(map(str, sorted(found)))


def one_call(control, target, mode):
    """The cycles of a call for all its inputs, for example "8 to 40"."""
    row = next(r for r in rows(f"control/{target}.tsv") if (r["program"], r["start"]) == (f"control.{control}", "0"))
    counts = [int(n) for n in row[f"{mode}.0"].split(",")]
    return {1: "{0}", 2: "{0} or {1}"}.get(len(counts), "{0} to {1}").format(min(counts), max(counts))


def cycles_of_a_division(*settings):
    """The least and the most cycles of `div`, the same in all these settings. An addition takes one cycle."""
    found = set()
    for target, column in settings:
        counts = {r["program"]: r[column] for r in rows(f"operand/{target}.tsv") if r["start"] == "0"}
        found.add(tuple(int(n) - int(counts["operand.add"]) + 1 for n in counts["operand.div"].split(",")))
    return one(found)


ON_IBEX = cycles_of_a_division(("ibex-small", "none.0"), ("ibex-opentitan", "off.0"))
ON_HAZARD3 = cycles_of_a_division(("hazard3-default", "none.0"))


def elsewhere(target, wait, codes, word):
    """What the mode does in another setting to the codes that it exposes or hides in the main one."""
    return S["main result elsewhere"][f"{target}, {wait} wait states"][f"the {codes}"][word]


# In how many random programs one planted fault in the replay shows. The check of this fault looks for the same number.
LINE_FREED_EARLY = re.search(r"([0-9]+) programs", next(f.reason for f in plant_faults.FAULTS if f.name == "line-freed-early"))[1]


def cycles_saved(repair):
    """Of the slower path, for every build at both start addresses, with the mode off and on."""
    build, times = ("function", "compiler", "level", "start"), ("slowest off", "slowest on")
    plain = {tuple(r[k] for k in build): r for r in rows("repairs.tsv") if r["variant"] == "plain"}
    return [int(plain[tuple(r[k] for k in build)][time]) - int(r[time])
            for r in rows("repairs.tsv") if r["variant"] == repair for time in times]


def all_of(found, total):
    return f"all {total}" if found == total else f"{found} of {total}"


def none_of(counts):
    """The word for a list of counts that all have to be zero."""
    return "SOME" if any(counts) else "none"


def paths_of(function):
    """How many paths each code of a function with a branch on a secret has. All of them have the same number."""
    counts = Counter(r["program"] for r in rows("corpus/ibex-opentitan.tsv")
                     if r["program"].startswith(f"{function}.") and r["start"] == "0")
    return one(n for n in counts.values() if n > 1)


def in_words(number):
    """A small number in words, as at the beginning of a sentence."""
    return {0: "None", 1: "One", 2: "Two", 3: "Three", 4: "Four", 6: "Six", 9: "Nine"}.get(number, str(number))


def with_slower_memory(name):
    """The differences of a control at start 0 with the mode on, for one, two and three extra cycles per fetch."""
    return "{}, {} and {}".format(*(one(control_difference(target, name, f"on.{wait}", starts=("0",))
                                        for target in ("ibex-opentitan", "cv32e40s")) for wait in (1, 2, 3)))


def second_counts():
    """The number of counts in the tables of the second way: one per line and setting."""
    tables = [path.read_text().splitlines() for path in (ROOT / "crosscheck/results").glob("counts*.tsv")]
    return sum((len(lines) - 1) * (len(lines[0].split("\t")) - 3) for lines in tables)


CLAIMS = [Claim(*c) for c in (
    # ---- README.md
    ("README.md", f"The mode **exposes the branch in {MAIN['exposed']} of the {MAIN['codes']} compiled functions** here in which clang "
     f"put a branch on a secret, and hides it in {MAIN['hidden']}. The {MAIN['codes']} are different machine codes, "
     f"made from {in_words(S['functions that branch on a secret']).lower()} small C functions.",
     f"{NUMBERS}, main result, functions that branch on a secret"),
    ("README.md", "In the setting described below, a branch that is taken costs extra without the mode. In the "
     f"{MAIN['exposed']}, the side where it is not taken has extra work that takes exactly as long, so the two cancel until the mode "
     "makes both directions cost the same. In the "
     f"{MAIN['hidden']}, the work on both sides takes equally long.",
     "docs/rule.md, The costs, The rule as a formula, When the mode hides a branch, tests/test_rule.py, AsAFormula"),
    ("README.md", f"The core is the open Ibex in its `opentitan` configuration, simulated cycle by cycle from its source code (RTL). In the {MAIN['exposed']} the "
     f"total time of a call depends on the secret only once the mode (`data_ind_timing`) is on, and in the {MAIN['hidden']} only while it is "
     f"off. In {MAIN['both']} it depends on the secret in both states, and in another {MAIN['none']} in neither. So a timing test in one "
     "state does not cover the other.", f"{NUMBERS}, main result, ctcycles/cores.py"),
    ("README.md", f"By the usual rule, which forbids every branch on a secret, all {MAIN['codes']} fail in both states, "
     "so none of this is a reason to leave the mode off.",
     "docs/sources.md, What constant time means, docs/repairs.md, A rule for firmware, tests/test_trace.py"),
    ("README.md", "**The mode is not at fault.** What shows in the 14 is that the two sides of the branch take different times.",
     "docs/rule.md, The costs, docs/promises.md, The promises in short, Controls, tests/test_bench.py, BranchToNext"),
    ("README.md", f"The {in_words(S['functions that branch on a secret']).lower()} functions are modelled on code that compilers are "
     f"known to break, and the {MAIN['exposed']} codes come from {in_words(EXPOSED['functions']).lower()} of them. "
     "They were compiled without value barriers, a common repair that removes the branch from all of the "
     f"{MAIN['exposed']}. So {MAIN['exposed']} of {MAIN['codes']} does not say how often "
     "this happens in a library." if not EXPOSED_WITH_BARRIER else "NOT TRUE",
     f"{NUMBERS}, main result in builds and functions, results/repairs.tsv, docs/method.md, The programs, docs/sources.md, Compilers"),
    ("README.md", "This is a simulation of the core, not of OpenTitan firmware. The cache is off, the core inserts no random dummy "
     "instructions, memory answers at once (fast memory, no wait states), and functions begin on a word boundary.",
     "ctcycles/cores.py, docs/method.md, The system"),
    ("README.md", "No other setting measured here exposes more codes." if MOST_EXPOSED else "NOT TRUE",
     f"{NUMBERS}, start 0 by setting, start 2 by setting"),
    ("README.md", "Code that keeps its secrets out of branches and addresses does not have this problem.** With the mode on, two runs that "
     "begin with a reset, execute the same instructions at the same addresses and use the same data addresses take the same time on Ibex "
     "`opentitan` and on CV32E40S, whatever numbers they compute with. A proof on the source code covers every program and every memory speed, but no "
     "interrupts, traps or accesses to control registers. On Ibex it begins with the mode already on, which in reality software has to do."
     if NO_DIFFERENCE_POSSIBLE else "NOT TRUE", "docs/proof.md, results/cores.json, results/cores_second.json"),
    ("README.md", "The numbers change with the setting (docs/settings.md). CV32E40S is the other core here with such a mode. Its PC "
     f"hardening guards against injected faults, is on after reset and changes what a branch costs. Of the {MAIN['codes']} codes the mode exposes and "
     "hides this many, over all settings of `docs/settings.md`:", "docs/settings.md, docs/method.md, The system, docs/rule.md, The costs"),
    ("README.md", "On Ibex with a warm cache the first two rows also hold for slower instruction memory, up to two extra cycles per fetch."
     if SAME_WHEN_WARM else "NOT TRUE", f"{NUMBERS}, counts with a warm cache, start 0 by setting, start 2 by setting"),
    ("README.md", f"In every setting measured at least {min(v['differ on'] for v in AT_BOTH)} of the {MAIN['codes']} differ with the mode "
     "on.", f"{NUMBERS}, start 0 by setting, start 2 by setting"),
    ("README.md", f"Another {S['machine codes'] - MAIN['codes']} codes have no branch on a secret and take the same time for every secret.",
     f"{NUMBERS}, machine codes, docs/settings.md, Path and time, results/verdicts.tsv"),
    ("README.md", f"With the mode off and fast memory, a branch costs at least {in_words(EXTRA['ibex-opentitan']).lower()} cycle less if it "
     "is not taken. The mode removes this advantage. In the figure, the path on which more branches fall through gets slower, compared "
     "with the other path (exact rule).", "docs/rule.md, The costs, tests/test_rule.py, AsAFormula"),
    ("README.md", f"In the {MAIN['none']} codes with dashed lines no path falls through more often than another.",
     "tests/test_report.py, OneWay, docs/settings.md, Memory speed and core"),
    ("README.md", "**If both took the same time before, the branch is now exposed**, as in the example.",
     "docs/rule.md, The costs, tests/test_rule.py, AsAFormula"),
    ("README.md", "If that path was ahead by exactly what it loses, the branch is now hidden.",
     "docs/rule.md, The costs, tests/test_rule.py, AsAFormula"),
    ("README.md", "The manual makes its promises for single instructions (docs/promises.md), and they help.",
     "docs/promises.md, The promises in short"),
    ("README.md", "Each line is one machine code, and lines that would cover each other lie side by side. The height is the extra time, "
     "in cycles, of the path on which more branches fall through, that is, are not taken (exact definition, also for the "
     f"{MORE_PATHS} codes with more than two paths).",
     "ctcycles/pairs.py, tools/make_figure.py, docs/method.md, The difference between two paths"),
    ("README.md", f"Slope chart with one line for each of {MAIN['codes']} machine codes, from its difference in cycles with the mode "
     "off to its difference with the mode on.", "tools/make_figure.py, results/differences.tsv"),
    ("README.md", "The interactive page shows two paths of every code, cycle by cycle.",
     "docs/index.html, docs/paths.json, tools/make_page.py"),
    ("README.md", f"{MAIN['exposed']} lines start at zero and end at {ends('exposed', 'on')} cycles. {MAIN['hidden']} lines "
     f"start at {ends('hidden', 'off')} and end at zero. {MAIN['both']} differ in both states and {MAIN['none']} in neither.",
     "results/differences.tsv"),
    ("README.md", f"{'No' if not WAY['down'] else 'SOME'} line goes down.", f"{NUMBERS}, way of the mode"),
    ("README.md", f"An earlier repository, constant-time-mcu, has {S['functions']} small functions without a branch on a secret in the "
     f"C code. Four versions of clang ({', '.join([*COMPILERS.values()][:-1])} and {[*COMPILERS.values()][-1]}, each on its own) at "
     f"five optimisation levels give {S['builds']} builds for RV32IMC, with the value barriers in the C code (explained below) switched "
     f"off. These are {S['machine codes']} different machine codes. {S['builds that branch on a secret']} of the builds, or {MAIN['codes']} "
     "of the codes, have such a branch.",
     f"{NUMBERS}, and the results of constant-time-mcu"),
    ("README.md", "C promises nothing about time, so this is no error of the compiler.", "docs/sources.md, Compilers"),
    ("README.md", "The codes also ran on two cores without such a mode, Ibex `small` and Hazard3 (results).",
     "docs/method.md, The system, docs/promises.md, The promises in short"),
    ("README.md", f"The {MAIN['exposed']} exposed codes are {EXPOSED['builds']} builds, "
     f"and {FUNCTIONS['ct_cmovznz_u64']['exposed']} of the {MAIN['exposed']} belong to `ct_cmovznz_u64`. The "
     f"{FUNCTIONS['ct_add128']['hidden']} hidden ones are all {FUNCTIONS['ct_add128']['builds']} builds of `ct_add128`, whose "
     "rare side random inputs almost never reach (all functions).",
     f"{NUMBERS}, main result in builds and functions, main result by function, docs/settings.md, The functions, docs/method.md, Paths and secrets"),
    ("README.md", "clang can turn a select into a branch over one move, as Frank Denis showed for 32-bit RISC-V.",
     "docs/rule.md, One function, step by step, docs/sources.md, Compilers"),
    ("README.md", f"In {SKIPS['one instruction']} of the {SKIPS['codes']} exposed codes every branch on the secret skips exactly one "
     f"instruction, {'mostly' if 2 * SKIPS['one move'] > SKIPS['one instruction'] else 'seldom'} a move.",
     f"{NUMBERS}, codes whose branches skip"),
    ("README.md", f"In these {SKIPS['one instruction']}, branch and skipped instruction take this many cycles in the setting of the figure:",
     "docs/rule.md, The costs, tests/test_rule.py, AsAFormula"),
    ("README.md", "In a loop this adds up. An example makes such a select for each of the 32 bits of a secret (clang 18.1.3 at `Os`). In "
     "this setting it always takes 296 cycles with the mode off, and 361 plus the number of set bits with it on.",
     "tests/test_check_function.py, test_in_a_loop_the_time_counts_the_bits"),
    ("README.md", "Here the equal times are a coincidence of this core and this memory.",
     "docs/settings.md, Memory speed and core, results/differences.tsv"),
    ("README.md", "In the controls, arms that are padded on purpose to make up for the taken branch are exposed as well."
     if control_difference("ibex-opentitan", "padded-for-one", "off.0") == "0" != control_difference(
        "ibex-opentitan", "padded-for-one", "on.0") else "NOT TRUE", "docs/promises.md, Controls, results/control/"),
    ("README.md", f"In the {MAIN['hidden']} hidden codes this is a coincidence, too, and it ends in other settings. It is no "
     "coincidence if both arms hold the same instructions, under conditions that docs/rule.md names. No code here has such arms.",
     "docs/rule.md, When the mode hides a branch, results/arms/, tests/test_bench.py, WrittenInAnotherWay, tests/test_trace.py"),
    ("README.md", "In the setting of the figure, a call that "
     "divides by a secret takes {} cycles for zero and {} otherwise, and with the mode on always {} (controls).".format(
         *one_call("divide", "ibex-opentitan", "off").split(" or "), one_call("divide", "ibex-opentitan", "on")),
     "results/control/ibex-opentitan.tsv, control.divide"),
    ("README.md", f"The {S['builds that branch on a secret']} builds with a branch on the secret, in the setting of the figure "
     "({} exposed, {} hidden, {} with a difference in both states, {} in neither):".format(
         EXPOSED["builds"], HIDDEN["builds"], IN_BOTH, S["main result in builds and functions"]["none"]["builds"]),
     f"results/repairs.tsv, {NUMBERS}, main result in builds and functions"),
    ("README.md", f"A value barrier is an empty `asm` statement that hides a value from the compiler, such as the mask of a select. "
     f"With it all {len(EXPOSED_BUILDS)} exposed builds lose the branch. The {BARRIER['still branch']} builds of `ct_add128` keep "
     "theirs, which comes from a 64-bit comparison. With the mode on, another start address or slower memory can make their "
     "time depend on the secret again. In 32-bit halves the function needs no such comparison."
     if not EXPOSED_WITH_BARRIER and DIFFERS_AGAIN == {BARRIER["still branch"]} else "NOT TRUE",
     f"results/repairs.tsv, results/origin.tsv, {NUMBERS}, ct_add128 with a barrier, by extra cycles per fetch"),
    ("README.md", "treat a branch on a secret as an error in the binary, whatever the core promises. Hide the mask, keep "
     "to pieces no wider than a register, then read the machine code (more). Run timing tests in the state in which the product runs, "
     "with inputs that reach both sides of every branch.", "docs/repairs.md, A rule for firmware, docs/method.md, Paths and secrets"),
    ("README.md", "Every run behind these numbers gives the right output and executes exactly the instructions that a separate model "
     "expects.", "ctcycles/bench.py, ctcycles/measure.py, tools/demo.py, tests/test_bench.py"),
    ("README.md", "Two rules predict the counts of programs that were not used to set them up. A list of costs, most of them from the "
     f"manuals, gets {ALL_OF_UNSEEN} {sum(n for n, _ in UNSEEN['costs']):,} right with fast memory and no branch predictor. A replay of "
     f"the fetches gets {ALL_OF_UNSEEN} {sum(n for n, _ in UNSEEN['fetch']):,} right (docs/rule.md).",
     "results/predictions.tsv, docs/rule.md, Where the costs are documented, How well they predict"),
    ("README.md", "A second simulator and a second evaluation share only the cores, the programs with their inputs and outputs, and "
     f"three definitions with the first. All {second_counts():,} counts that were measured both ways are equal (crosscheck/).",
     "docs/method.md, What guards the numbers, crosscheck/compare.py"),
    ("README.md", f"Each of {len(plant_faults.FAULTS)} planted faults is caught by the check named for it (results/faults.tsv).",
     "results/faults.tsv, python3 tools/plant_faults.py --table"),
    ("README.md", "On Ubuntu 24.04, without a compiler for RISC-V. In a container leave out `sudo` and run "
     "`export DEBIAN_FRONTEND=noninteractive` first:",
     "Makefile, demo, the packages python3.12 and tzdata of Ubuntu 24.04"),
    ("README.md", "The demo downloads and builds Ibex, measures the codes of the figure again and compares them with the published numbers, in one to two "
     "minutes. `make check` runs "
     "the tests and compares this page with the results (about six minutes). `make numbers` is the second half of it and needs only "
     "Python 3.10 or later. `make verify` measures the counts in `results/` again (about half an hour).", "tools/demo.py, Makefile"),
    ("README.md", "This simulates published source code with a simple model of the memory. It says "
     "nothing about a cold cache, finished chips, power, contention or fault attacks.",
     "bench/bench.cpp, ctcycles/cores.py, docs/method.md, The system, Threat model and limits"),
    ("README.md", "A difference in cycles is not an attack, and nothing was attacked. Elsewhere a branch worth two cycles that runs many "
     "times in a call was enough, for keys on an Xtensa microcontroller (A. Cinal) and for the password of the boot loader on MSP430 "
     "(T. Goodspeed, 2008).",
     "docs/method.md, Threat model and limits, docs/sources.md, Compilers, Balanced branches"),
    ("README.md", "The observer here sees only the total time of a call (start-to-end timing), exact to the cycle.", "docs/method.md, Threat model and limits"),
    ("README.md", "`opentitan` is the name of a configuration of Ibex. The chip of the OpenTitan project has memory of another "
     "kind, for which there is no table here (more). Its library guards a select against such a branch (sources). Above the lowest security "
     "level it sets the mode together with random dummy instructions and a jittery clock (sources). Then a single call tells less, but "
     f"the mean over many calls still differs in all {len(FOUND)} codes that differ without such instructions (more). The clock is not simulated."
     if len(FOUND) == MAIN["differ on"] == sum(row["on"] != 0 for row in DUMMIES) else "NOT TRUE",
     "ctcycles/cores.py, docs/settings.md, Memory speed and core, Random dummy instructions, docs/sources.md, Documents, Compilers"),
    ("README.md", f"{OLDEST['of no other compiler']} of the {MAIN['codes']} codes come from clang {next(iter(COMPILERS.values()))} "
     "only. No library was compiled. GCC was not tried. It makes such branches as well (Frank Denis, Van Dijck and others, W. Wong "
     "in wolfSSL).", f"{NUMBERS}, docs/settings.md, The compiler, docs/method.md, The programs, docs/sources.md, Compilers"),
    ("README.md", "Deutschmann and others proved for an older version of the `small` Ibex that a branch costs the same either way if the "
     "timing mode is built in and on. Beside their experiment they note that balanced branches become possible. lowRISC's own "
     "`dit_test` measures a balanced branch with the mode off and on. Chroniton, a tool of Athalye and others, proves on the source code "
     "of a core that a whole program takes the same number of cycles for every secret. Wang and others verified, without the mode, what "
     "the time of the `small` Ibex can depend on. For CV32E40S with the mode on, FastPath proves that data reach the control of the "
     "core only through instructions such as branches, jumps and loads of more than a byte.",
     "docs/sources.md, Branches and the timing mode of these cores, Balanced branches, What hardware can promise"),
    ("README.md", "It was known when two arms take the same time (Dewald and others, Pouyanrad and others, Bognar and others). Compilers "
     "pad arms to the same time on purpose, with the cost of the taken branch counted in, such as those of GhostRider for a RISC-V processor "
     "(2015) and SecDivCon for a Cortex-M0. Winderix and others built a branch that costs the same either way into a RISC-V core, and "
     "explain why unequal arms still tell the secret.",
     "docs/sources.md, Balanced branches, Branches and the timing mode of these cores, What hardware can promise"),
    ("README.md", "**Compilers.** That they put branches on secrets into constant-time code is well known (Schneider and others, Liu "
     "and others, Frank Denis for 32-bit RISC-V, and for GCC the works named under Limits).", "docs/sources.md, Compilers"),
    ("README.md", "None was found that measures what switching such a mode on does to a branch with unequal arms.",
     "docs/sources.md, the end"),
    ("README.md", "The cores and compilers are downloaded and keep their own licences (THIRD_PARTY.md).",
     "THIRD_PARTY.md"),

    # ---- docs/rule.md
    ("docs/rule.md", "with memory that answers at once, at start address 0 modulo 4:", "results/corpus/ibex-opentitan.tsv"),
    ("docs/rule.md", "If the bit is 0, the branch is taken and skips one `mv`. If it is 1, the branch falls through and the "
     "`mv` runs.", "programs/corpus.json, ct_sel_and_or.clang18-O1"),
    ("docs/rule.md", "The whole call begins with the store that starts the clock ({0.store} cycle) and also holds the call ({0.jump}), the "
     "`andi` and the first `mv` ({0.alu} each) and the return ({0.jump}).".format(rule.COSTS["ibex-opentitan", "off"])
     if adds_up("off") and adds_up("on") else "NOT TRUE", "ctcycles/rule.py, results/corpus/ibex-opentitan.tsv"),
    ("docs/rule.md", f"In {SKIPS['one instruction']} of the {SKIPS['codes']} codes whose difference appears with the mode, "
     f"every branch on the secret skips exactly one instruction, and in {SKIPS['one move']} of these it is a move.",
     f"{NUMBERS}, codes whose branches skip"),
    ("docs/rule.md", "In the last one, `ct_cmovznz_u64` of clang 15.0.6 at `O2`, three of the four branches skip an `addi` and a jump, and lead "
     "to another `addi` that is wide and not aligned. Both ways take 4 cycles there with the mode off. With it on, the one that falls "
     "through takes 6 and the other one 5.",
     "tests/test_rule.py, AsAFormula"),
    ("docs/rule.md", f"Of the {MAIN['exposed']}, {ONCE['codes']} execute one branch on the secret and end "
     f"{ONCE['differences'][0]} cycle apart. The other {OFTEN['codes']} execute {often} and end {OFTEN['differences'][0]} "
     "cycles apart.", f"{NUMBERS}, exposed codes by executed branches on the secret"),
    ("docs/rule.md", "That cancels as long as both paths execute the same number of branches, which is the case for every "
     "pair of paths in the corpus.", "tests/test_trace.py"),
    ("docs/rule.md", f"`k` is what a taken branch costs extra with the mode off, "
     f"{one(EXTRA[core] for core in ('ibex-opentitan', 'cv32e40s'))} on both cores and {EXTRA[UNHARDENED]} on CV32E40S without PC "
     "hardening.", "ctcycles/rule.py, docs/rule.md, The costs"),
    ("docs/rule.md", f"With such memory this gives the measured differences of all {MAIN['codes']} codes, at both start addresses, on "
     f"Ibex `opentitan` and on CV32E40S with PC hardening and without. In the {MAIN['exposed']} exposed codes of the main result (the "
     "figure of the README) `w` and `m` are both 1 or both 4.", "tests/test_rule.py, AsAFormula"),
    ("docs/rule.md", "A `mul` costs one cycle like other arithmetic, except on Ibex `small` with "
     f"{rule.COSTS['ibex-small', 'none'].multiply} and on Hazard3 with the defaults of its parameters with "
     f"{rule.COSTS['hazard3-parameters', 'none'].multiply}.", "ctcycles/rule.py, results/cost/"),
    ("docs/rule.md", f"except the {rule.COSTS['hazard3-parameters', 'none'].multiply} cycles of a `mul`, which were read off a small "
     "program.", "results/cost/hazard3-parameters.tsv"),
    ("docs/rule.md", f"{'No' if not any(S['way of the mode'][start]['down'] for start in ('start 0', 'start 2')) else 'SOME'} two "
     f"paths in the corpus go the other way, in any of the {len(SETTINGS)} settings of settings.md.",
     f"{NUMBERS}, way of the mode, tests/test_report.py, OneWay"),
    ("docs/rule.md", "With memory that answers at once the mode adds `c + k*m` to the difference between them, by the two expressions "
     "above, and this sum is never negative in the corpus if one of them falls through more often.", "tests/test_rule.py, AsAFormula"),
    ("docs/rule.md", "In the random programs below, the mode moves up to {down at most} of {pairs of paths} pairs of paths the other "
     "way in one setting.".format_map(S["way of the mode"]["random programs"]), f"{NUMBERS}, way of the mode"),
    ("docs/rule.md", f"The {MAIN['hidden']} hidden codes are `ct_add128`. One side executes `sltu` and a jump, the other `lw` "
     "and `sltu`. While memory answers at once that is 1 + 2 cycles against 1 + 1 + 1, because the `sltu` has to wait one "
     "cycle for the loaded value.", "programs/corpus.json, ctcycles/rule.py"),
    ("docs/rule.md", "With `restrict` pointers clang 18.1.3 leaves the load out, the branch skips a single `sltu`, and in the main "
     "setting (that of the figure) the mode exposes it: 0→2 cycles, one for the `sltu` and one because it is wide and not aligned.",
     "tests/test_bench.py, WrittenInAnotherWay"),
    ("docs/rule.md", "The coincidence holds at start address 0 modulo 4. There the two sides differ again in every setting measured with "
     "slower memory and no cache. At 2 modulo 4 it is the other way round: they differ with fast memory, and a data memory that is one "
     "cycle slower makes them equal.",
     "results/differences.tsv, tests/test_report.py"),
    ("docs/rule.md", "No code of the corpus has two such arms.", "tests/test_trace.py"),
    ("docs/rule.md", "In 120 more programs the second arm is the first one with its registers renamed one to one, and with other constants "
     "and offsets where it has any. The two begin at the same address modulo 8, and the same words stand after both. With the mode on both "
     "paths take the same time in all 120, on both cores and at every speed of the table (tests/test_bench.py).",
     "ctcycles/assembly.py, renamed_arm_programs, tests/test_bench.py, test_registers_renamed_one_to_one"),
    ("docs/rule.md", f"{len(assembly.arm_programs())} programs try this. They have {len(assembly.SHAPES)} arms of one to "
     f"{max(map(len, assembly.SHAPES))} instructions and a jump, among them loads, multiplications and divisions, and place the two copies "
     "of an arm at every pair of even addresses modulo 8.", "ctcycles/assembly.py, results/arms/"),
    ("docs/rule.md", "If one arm stores the value that it has just loaded and the other one an older value, only the first one has to "
     "wait, and with memory that answers at once it takes one cycle more on both cores.", "tests/test_bench.py, Arms"),
    ("docs/rule.md", "CV32E40S without PC hardening gives the same numbers. With the mode off, none of these programs takes the "
     "same time on both paths if its arms lie at the same address modulo 4.", f"{NUMBERS}, equal arms, tests/test_report.py"),
    ("docs/rule.md", f"Slower memory stands for {', '.join(map(str, measure.WAITS[1:-1]))} and {measure.WAITS[-1]} extra cycles per fetch "
     "together.",
     "results/arms/"),
    ("docs/rule.md", "The programs `sweep.*` check those, over 0 to 8 instructions, for every width of the branch, of the "
     "skipped instructions and of the target, at both start addresses.",
     "ctcycles/assembly.py"),
    ("docs/rule.md", "From two extra cycles per fetch on, every difference in the tables of the corpus is a whole number of fetches, "
     "unless fetches overlap or a cache is on."
     if not any(S["differences that are no whole number of fetches"][wait][0] for wait in ("2", "3")) else "NOT TRUE",
     f"{NUMBERS}, differences that are no whole number of fetches"),
    ("docs/rule.md", f"The replay covers {measure.WAITS[0]} to {measure.WAITS[-1]} extra cycles per fetch, the simple rule and the row on "
     f"many operands only {one(measure.WAITS_OF['operand'])}.", "ctcycles/predict.py, ctcycles/measure.py"),
    ("docs/rule.md", "With the predictor it misses {1:,} of {0:,} counts of the corpus, and {3:,} of {2:,} of the four groups "
     "named below.".format(*PREDICTED["costs corpus with a branch predictor"], *WITH_PREDICTOR), "results/predictions.tsv"),
    ("docs/rule.md", f"These four groups are {sum(n for n, _ in UNSEEN['costs']):,} counts of the simple rule and "
     f"{sum(n for n, _ in UNSEEN['fetch']):,} of the replay, and "
     f"{none_of(missed for found in UNSEEN.values() for _, missed in found)} is wrong.", "results/predictions.tsv"),
    ("docs/rule.md", "The rules as first committed (49ad340 and 21a4928) lacked two waits, that of a jump on CV32E40S for its register "
     "and one in how Ibex `opentitan` frees a line buffer. They already get the first three groups right, and miss thousands of counts "
     "of the random programs here, which were drawn (31dcc26 and 262a6d2) after the last correction (cc385bc).",
     "the history of ctcycles/rule.py, ctcycles/fetch.py and programs/assembly.json"),
    ("docs/rule.md", f"They are {assembly.RANDOM_PROGRAMS} sequences", "ctcycles/assembly.py, random_programs"),
    ("docs/rule.md", "They come in 27 styles.", "ctcycles/assembly.py, random_programs"),
    ("docs/rule.md", "Some faults in the replay show in a few of the programs only, which is why there are so many. If it lets Ibex "
     f"`opentitan` use a line buffer again one cycle too early, it is wrong for {LINE_FREED_EARLY} of the {assembly.RANDOM_PROGRAMS}, "
     "and only with one extra cycle per fetch.",
     "tools/plant_faults.py and results/faults.tsv, line-freed-early"),
    ("docs/rule.md", f"Of the {S['barrier cells']} pairs of a barrier program and a start address, "
     f"{S['barrier cells'] - S['barrier cells that the corpus does not have']} have the machine code of a plain build.", NUMBERS),
    # `mulh` and `ret`: the same costs in both configurations, and other counts.
    ("docs/rule.md", "On CV32E40S a jump right after one of them can also cost less than the list says."
     if all(int(one_call("multiply-high", UNHARDENED, mode)) < int(one_call("multiply-high", "cv32e40s", mode)) for mode in ("off", "on"))
     else "NOT TRUE", "results/control/, control.multiply-high"),

    # ---- docs/settings.md
    ("docs/settings.md", "functions at an address that is 0 modulo 4.", "docs/method.md"),
    ("docs/settings.md", f"The instruction memory takes {measure.WAITS[0]} to {measure.WAITS[-1]} extra cycles for a fetch, "
     f"as the first column says. All functions begin at 0 modulo 4. A field such as {four_numbers(EXAMPLE)} holds four numbers. The "
     f"time depends on the secret in {EXAMPLE['differ off']} of the {EXAMPLE['codes']} machine codes with the mode off and in "
     f"{EXAMPLE['differ on']} with it on. The mode exposes this in {EXAMPLE['exposed']} codes and hides it in {EXAMPLE['hidden']}.",
     "bench/bench.cpp, results/corpus/"),
    ("docs/settings.md", f"In {WAY['codes'] - WAY['codes that never move']} of the {WAY['codes']} codes the mode raises it in all "
     f"{len(SETTINGS)} settings. In the other {WAY['codes that never move']} the two paths take the same time in every setting."
     if ALWAYS_UP else "NOT TRUE", f"{NUMBERS}, way of the mode, tests/test_report.py, OneWay"),
    ("docs/settings.md", "With one extra cycle per fetch, one more instruction behind the call changes the difference for 23 of the "
     f"{S['cells that branch on a secret']} pairs of a code and a start address with the mode off, and for 21 with it on.",
     "tests/test_bench.py, AroundTheCall"),
    ("docs/settings.md", "With the mode off and no extra cycle for fetches, the extra cost of a taken branch is one cycle lower there if a "
     "load or store stands right before the branch, unless the branch needs the loaded value.", "tests/test_bench.py, BehindALoad"),
    ("docs/settings.md", f"With up to two extra cycles per fetch, served one by one, each of the {WARM['counts']} counts of the corpus "
     "is the one with the cache off and fast memory. The field is "
     f"{one(four_numbers(setting('ibex-opentitan-warm-cache', wait)) for wait in range(3))}."
     if SAME_WHEN_WARM else "NOT TRUE", f"{NUMBERS}, counts with a warm cache, start 0 by setting"),
    ("docs/settings.md", "On slower memory this ends. With three extra cycles some counts are others, and with five the time of a call "
     "can depend on the call before it.", "tests/test_bench.py"),
    ("docs/settings.md", f"These tables, and the warm cache with up to two extra cycles, are the {len(SETTINGS)} settings of this page. "
     "Without an extra cycle both columns of the first table are the same one.", "ctcycles/report.py, SETTINGS, tests/test_report.py, "
     "SameDifferences"),
    ("docs/settings.md", f"With the mode on and fast memory, the core does not matter.** Each of the {MAIN['codes']} codes has the same "
     "difference on Ibex `opentitan` and on CV32E40S, with PC hardening and without it.", "tests/test_report.py, SameDifferences"),
    ("docs/settings.md", f"With fast memory the {MAIN['exposed']} exposed codes need a core on which a branch that is not taken is exactly "
     f"{in_words(EXTRA['ibex-opentitan']).lower()} cycle cheaper than a taken one. On CV32E40S without PC hardening it is "
     f"{in_words(EXTRA[UNHARDENED]).lower()} cycles cheaper. There all {elsewhere(UNHARDENED, 0, 'exposed', 'both')} differ in both states, and the "
     "mode exposes two others, {} and {}. The {} hidden codes are the same.".format(
         *sorted(f"`{r['program'].split('.')[0]}`" for r in rows("differences.tsv")
                 if (r["target"], r["wait"], r["start"], r["word"]) == (UNHARDENED, "0", "0", "exposed")),
         one((elsewhere(UNHARDENED, 0, "hidden", "hidden"), setting(UNHARDENED, 0)["hidden"], MAIN["hidden"]))),
     f"ctcycles/rule.py, {NUMBERS}, main result elsewhere, results/differences.tsv"),
    ("docs/settings.md", "Ibex with fast memory and the mode off is faster on the path that falls through in "
     f"{AT_ONCE['falls through faster']} codes, and equally fast on both in {MAIN['codes'] - MAIN['differ off']}.",
     f"{NUMBERS}, faster path by setting, main result"),
    ("docs/settings.md", "With the cache off and one to three extra cycles per fetch that path is the faster one in {} to {} codes, on "
     "both cores,".format(
        *ends_of(MOSTLY)), f"{NUMBERS}, faster path by setting"),
    ("docs/settings.md", "In {} to {} codes the mode then turns the difference round,".format(
        *ends_of(found["turned"] for found in SLOWER)), f"{NUMBERS}, faster path by setting"),
    ("docs/settings.md", "No other setting here exposes more codes." if MOST_EXPOSED else "NOT TRUE",
     f"{NUMBERS}, start 0 by setting, start 2 by setting"),
    ("docs/settings.md", f"At least {min(v['differ on'] for v in SETTINGS)} of the {MAIN['codes']} codes differ with the mode on.",
     f"{NUMBERS}, start 0 by setting"),
    ("docs/settings.md", "In the mean the mode makes the difference larger**, in every setting and at both start addresses. This is about "
     "its size, without the sign. In the main "
     f"setting the mean size over the {MAIN['codes']} codes goes from " + "{:.1f} to {:.1f} cycles.".format(*MEANS["ibex-opentitan", "0", "0"])
     if LARGER_IN_THE_MEAN else "NOT TRUE", "results/differences.tsv"),
    ("docs/settings.md", f"The size grows in {SIZES[1]} of them, shrinks in {SIZES[-1]} and stays in {SIZES[0]}. "
     f"{FUNCTIONS['ct_cmovznz_u64']['codes']} of the {MAIN['codes']} codes belong to one function. If each of the "
     f"{in_words(S['functions that branch on a secret']).lower()} functions counts once, the mean size goes from "
     "{:.1f} to {:.1f} cycles, and it grows in every setting as well.".format(*MEANS_BY_FUNCTION["ibex-opentitan", "0", "0"])
     if all(on > off for off, on in MEANS_BY_FUNCTION.values()) else "NOT TRUE",
     f"results/differences.tsv, {NUMBERS}, main result by function"),
    ("docs/settings.md", "The mode exposes more codes than it hides in {} settings, as many in {} and fewer in {}. {} of the {} repeat the "
     "main result: the warm cache, and CV32E40S with PC hardening.".format(
        *(sum((v["exposed"] > v["hidden"]) - (v["exposed"] < v["hidden"]) == sign for v in SETTINGS) for sign in (1, 0, -1)),
        in_words(sum(setting(target, wait) == setting("ibex-opentitan", 0) for target, wait in (
            ("ibex-opentitan-warm-cache", 0), ("ibex-opentitan-warm-cache", 1), ("ibex-opentitan-warm-cache", 2), ("cv32e40s", 0)))),
        sum(v["exposed"] > v["hidden"] for v in SETTINGS)),
     f"{NUMBERS}, start 0 by setting, counts with a warm cache, tests/test_report.py, SameDifferences"),
    ("docs/settings.md", f"With one to three extra cycles per fetch and no cache, at least {STILL_DIFFER} of the {MAIN['exposed']} differ "
     "with the mode off, on both cores and at both start addresses.", "results/differences.tsv"),
    ("docs/settings.md", "In the first table, one by one, Ibex hides {} codes with one extra cycle per fetch. {} are among the {} of the "
     "main setting. With two or three extra cycles it exposes the {} that it hides there.".format(
         setting("ibex-opentitan", 1)["hidden"], "Both" if elsewhere("ibex-opentitan", 1, "exposed", "hidden") == 2 else "NOT ALL",
         MAIN["exposed"], one(elsewhere("ibex-opentitan", wait, "hidden", "exposed") for wait in (2, 3))),
     f"{NUMBERS}, main result elsewhere"),
    ("docs/settings.md", "On CV32E40S with PC hardening, {} codes that are hidden with slower instruction memory are among the {}.".format(
        "all" if all(setting("cv32e40s", wait)["hidden"] == elsewhere("cv32e40s", wait, "exposed", "hidden") for wait in (1, 2, 3))
        else "NOT ALL", MAIN["exposed"]), f"{NUMBERS}, main result elsewhere"),
    ("docs/settings.md", f"Three codes show no difference in total time** in any of the {len(SETTINGS)} settings.",
     "tests/test_report.py, SameDifferences"),
    ("docs/settings.md", f"{in_words(len(FUNCTIONS))} of the {S['functions']} functions branch on a secret. The second column "
     f"says in how many of their {S['builds'] // S['functions']} builds.", f"{NUMBERS}, main result by function, programs/corpus.json"),
    ("docs/settings.md", f"Its macros `CTM_BARRIER32` and `CTM_BARRIER64` do nothing in the {S['builds']} builds.",
     "tools/make_corpus.py, and corpus/ctm.h of constant-time-mcu"),
    ("docs/settings.md", "In a field such as {codes} ({exposed}/{hidden}) the function has {codes} codes that branch, and the mode "
     "exposes {exposed} of them and hides none.".format_map(FUNCTIONS["ct_cmovznz_u64"]), f"{NUMBERS}, main result by function"),
    ("docs/settings.md", f"In how many of the {S['cells that branch on a secret']} cells that branch on a secret the time "
     "depends on it:", "results/verdicts.tsv"),
    ("docs/settings.md", f"With fast memory a taken branch costs at least {in_words(more_if_taken('hazard3-parameters')).lower()} cycle more on "
     "Hazard3 without its branch predictor, as on Ibex `opentitan` with the mode off, and at least "
     f"{in_words(more_if_taken('ibex-small')).lower()} on Ibex `small`.", "ctcycles/rule.py"),
    ("docs/settings.md", f"Each of the {MAIN['codes']} codes ran on two paths with {dummies.SEEDS:,} seeds for the random numbers."
     if len(DUMMIES) == MAIN["codes"] else "NOT TRUE", "ctcycles/dummies.py"),
    ("docs/settings.md", "The standard error of a mean is at most {} cycles at the highest rate and {} at the lowest.".format(
        *(Decimal(max(row[f"{rate}.error"] for row in DUMMIES)).quantize(Decimal("0.1"), ROUND_CEILING) for rate in RATES)),
     "results/dummies.tsv"),
    ("docs/settings.md", "Dummy instructions make the path harder to see, and do not take the branch away.** Without them one call is always "
     "enough to tell the two paths of the {} codes with a difference apart. With them, a guess from the time of a single call names the right "
     "path in {} of 100 cases at the highest rate and in {} at the lowest. Chance gives 50.".format(
         len(FOUND), *(least_to_most([row[f"{rate}.guess"] for row in FOUND], 0) for rate in RATES))
     if len(FOUND) + len(NOT_FOUND) == len(DUMMIES) and all(row["on"] for row in FOUND) else "NOT TRUE", "results/dummies.tsv"),
    ("docs/settings.md", f"The guess knows the times of {dummies.SEEDS // 2} calls on each path from before.",
     "ctcycles/dummies.py, right_guesses"),
    ("docs/settings.md", "A path with more instructions gets more dummy instructions as well. At the highest rate the difference is {} times as "
     "large as without them, while the whole call takes {} times as long.".format(
         least_to_most([row["000.mean"] / row["on"] for row in FOUND], 0), least_to_most([row["000.call"] / row["call"] for row in FOUND], 0)),
     "results/dummies.tsv"),
    ("docs/settings.md", "In the {} codes whose two paths have equally many instructions the means stay within three standard errors of zero. "
     "So no difference was found, but a small one can be there.".format(len(NOT_FOUND))
     if all(abs(row[f"{rate}.mean"]) < 3 * row[f"{rate}.error"] for row in NOT_FOUND for rate in RATES) else "NOT TRUE", "results/dummies.tsv"),
    ("docs/settings.md", "The two arms of `ct_add128`, 16 times in a row, take the same time with the mode on. With dummy instructions at the "
     "highest rate as well, they are {:.0f} cycles apart in the mean (standard error {:.0f}).".format(
         ARMS_IN_A_ROW["000.mean"], ARMS_IN_A_ROW["000.error"])
     if ARMS_IN_A_ROW["on"] == ARMS_IN_A_ROW["more"] == 0 and ARMS_IN_A_ROW["000.mean"] > 4 * ARMS_IN_A_ROW["000.error"] else "NOT TRUE",
     "results/dummies.tsv, ctcycles/assembly.py, row_programs"),
    ("docs/settings.md", "A function with compressed instructions can begin at an address that is 0 or 2 modulo 4.", "docs/method.md"),
    ("docs/settings.md", f"{OTHER_START['other differences']} of the {MAIN['codes']} codes have other differences at the other address on "
     f"Ibex `opentitan`. With the mode on, {len(ONE_START_ONLY)} of them differ at only one of the two addresses.",
     f"{NUMBERS}, start 2 against start 0"),
    ("docs/settings.md", "J. Y. Xu built a tool that checks a program on Ibex for many base addresses at once, all of them multiples "
     "of 256.", "docs/sources.md, What hardware can promise"),
    ("docs/settings.md", "Ibex `opentitan` fetches lines of eight bytes, so on slower memory a count can also depend on the address modulo 8. The "
     "functions here begin at 0 or 2 modulo 8.", "tests/test_bench.py, Address, ctcycles/layout.py"),
    ("docs/settings.md", "The tables from above again, for functions that begin at 2.", f"{NUMBERS}, start 2 by setting"),
    ("docs/settings.md", "With a warm cache the field is {} for up to two extra cycles per fetch, as with fast memory.".format(
        one(four_numbers(setting(target, wait, start=2)) for target, waits in
            (("ibex-opentitan", (0,)), ("ibex-opentitan-warm-cache", (0, 1, 2))) for wait in waits)),
     f"{NUMBERS}, start 2 by setting"),
    ("docs/settings.md", f"In {'no' if not S['way of the mode']['start 2']['down'] else 'SOME'} setting does the mode move a difference "
     f"down, and in every setting at least {FEWEST_AT_2} of the {MAIN['codes']} codes differ with the mode on.",
     f"{NUMBERS}, way of the mode, start 2 by setting"),
    ("docs/settings.md", "With the cache off and one to three extra cycles per fetch, one by one, the mode hides more codes than it "
     f"exposes. The most are {EXTREME['hidden']} against {EXTREME['exposed']}, on Ibex `opentitan` with one extra cycle."
     if MORE_HIDDEN_AT_2 and EXTREME == setting("ibex-opentitan", 1, start=2) else "NOT TRUE", f"{NUMBERS}, start 2 by setting"),
    ("docs/settings.md", f"Two of the three codes that differ in none of the {len(SETTINGS)} settings at 0 do so here with one extra cycle "
     "per fetch, one by one: `ct_table_scan` at `Os` and `Oz`, on Ibex `opentitan` with the cache and the mode off, and on Hazard3.",
     "tests/test_report.py, OneWay, results/corpus/"),
    ("docs/settings.md", "The oldest version makes {} of the {} codes, and no other version makes any of these. It branches in "
     "{} of the {} functions. The newer ones do so in {}:".format(
         OLDEST["of no other compiler"], MAIN["codes"], OLDEST["functions"], S["functions"],
         either(sorted({found["functions"] for found in NEWER}))), f"{NUMBERS}, main result by compiler"),
    ("docs/settings.md", f"The corpus has {S['cells']} cells of a code and a start address. In "
     f"{S['cells that branch on a secret']} of them the path, that is the sequence of executed instructions, depends on the "
     "secret.", NUMBERS),
    ("docs/settings.md", f"The other {S['cells'] - S['cells that branch on a secret']} cells have one path for every secret, "
     "and in every setting of this page they have one time, too.", "results/verdicts.tsv, tests/test_report.py"),

    # ---- docs/repairs.md
    ("docs/repairs.md", f"The tables cover the {REPAIRED['plain']['builds']} builds that branch on a secret, at start address 0 "
     "modulo 4.", "results/repairs.tsv"),
    ("docs/repairs.md", f"It removes the branch in {BARRIER['builds'] - BARRIER['still branch']} of {BARRIER['builds']} builds.",
     "results/repairs.tsv"),
    ("docs/repairs.md", f"from no cycle to {BARRIER['cycles'][2]} cycles more, {BARRIER['cycles'][1]:g} in the median.",
     "results/repairs.tsv, asm_barrier"),
    ("docs/repairs.md", f"with every barrier, in all {BARRIER['still branch']} builds.", "results/repairs.tsv"),
    ("docs/repairs.md", f"Its optimised intermediate code contains no branch and no select in any of the "
     f"{sum(r['variant'] == 'plain' for r in ORIGIN if r[DECISIONS] == '0')} builds", "results/origin.tsv"),
    ("docs/repairs.md", f"It takes the difference away from {HIDDEN['builds']} of these builds, all of `ct_add128`, and in "
     f"{EXPOSED['builds']} others the total time shows the branch only with the mode on.",
     f"{NUMBERS}, main result in builds and functions"),
    ("docs/repairs.md", f"constant-time-mcu built the same {S['builds that branch on a secret']} builds with two published sets of "
     f"them, without the flag that is for x86 only, and all {S['builds that branch on a secret']} keep the branch.",
     "[docs/results/rq3.md of constant-time-mcu](https://github.com/can-yazicioglu/constant-time-mcu/blob/v0.1.1/docs/results/"
     "rq3.md), S3 flags, S3 and S4 flags"),
    ("docs/repairs.md", "The coding rules of NaCl from 2011 count every comparison in C as a branch", "docs/sources.md, Compilers"),
    ("docs/repairs.md", "With 32-bit numbers only, as the rule for firmware asks for, and the carries joined by `|`, clang 18.1.3 makes "
     "no branch on them at any level.", "tests/test_programs.py, WiderThanARegister"),
    ("docs/repairs.md", "clang 18.1.3 can do the same with an addition or subtraction of 96 or 128 bits in one type (`_BitInt`), and with "
     "a 64-bit shift by a variable amount.", "tests/test_programs.py, WiderThanARegister"),
    ("docs/repairs.md", "It differs in {} of the {} codes here, with the {} exposed ones among them. In {} codes of `ct_add128` and {} of "
     "`ct_table_scan` it is the same.".format(
         sum(found["numbers differ"] for found in LENGTHS.values()), MAIN["codes"], LENGTHS["exposed"]["numbers differ"],
         LENGTHS["hidden"]["codes"], LENGTHS["none"]["codes"])
     if LENGTHS["exposed"]["codes"] == LENGTHS["exposed"]["numbers differ"]
     and sum(found["codes"] - found["numbers differ"] for found in LENGTHS.values()) == LENGTHS["hidden"]["codes"] + LENGTHS["none"]["codes"]
     else "NOT TRUE", f"{NUMBERS}, branching codes whose number of instructions depends on the secret"),
    ("docs/repairs.md", "With a barrier after the comparison and the mode on, the difference is gone at start address 0 as long "
     f"as memory answers at once. It is back in {all_of(REPAIRED_AT_2['asm_barrier']['differ on'], BARRIER['still branch'])} builds "
     "at start address 2, and in {} with slower instruction memory that serves one fetch at a time.".format(
         all_of(one(on for wait, (_, on) in WITH_BARRIER.items() if wait != "0"), BARRIER["still branch"])),
     f"results/repairs.tsv, {NUMBERS}, ct_add128 with a barrier, by extra cycles per fetch"),
    ("docs/repairs.md", "**Two arms that take equally long.** The mode then hides the branch, but where the arms stand, what follows them "
     "and how fast the memory is count as well (rule.md).",
     "tests/test_rule.py, AsAFormula, results/arms/, docs/rule.md, When the mode hides a branch"),
    ("docs/repairs.md", "All four compilers turn this into code without a branch at all five levels. With fast memory it is at least "
     f"{min(cycles_saved('halves'))} cycles faster than the slower path of the original, and it is never larger."
     if REPAIRED["halves"]["bytes"][2] <= 0 else "NOT TRUE", "results/repairs.tsv, results/origin.tsv"),
    ("docs/repairs.md", f"also works in all {REPAIRED['logic']['builds'] - REPAIRED['logic']['still branch']} builds and is "
     "slightly larger.", "results/repairs.tsv"),

    # ---- docs/your-function.md
    ("docs/your-function.md", "Then the list is empty, and every call takes 11 cycles in both states.",
     "tests/test_check_function.py, test_the_example_of_the_page"),
    ("docs/your-function.md", "With the mode on, a call takes 361 cycles and one more for every bit of the secret that is set. With the mode "
     "off every call takes 296.", "tests/test_check_function.py, test_in_a_loop_the_time_counts_the_bits"),
    ("docs/your-function.md", "for every bit of a secret and adds them up. At `Os` clang 18 turns the choice into a branch:",
     "tests/test_check_function.py, test_in_a_loop_the_time_counts_the_bits"),
    ("docs/your-function.md", "The positions of the secret arguments, counted from 0, with a `--secret` for each.", "tools/check_function.py"),
    ("docs/your-function.md", "an address that is 2 modulo 4", "tools/check_function.py, --start"),
    ("docs/your-function.md", f"An argument is a number of 32 bits, or `@` and up to {check_function.MOST_BYTES:,} bytes in base 16 for a pointer to "
     "these bytes. `@00x512` stands for 512 bytes of zero, for example as room for an output. A number of 64 bits takes two arguments, the "
     "lower half first.", "tools/check_function.py"),
    ("docs/your-function.md", "calls of at most about 100,000 cycles", "bench/bench.cpp, which ends a run of two calls after 200,000"),

    # ---- docs/promises.md
    ("docs/promises.md", "Copies of 19 of these programs have every branch leading to the next instruction, and a secret still decides "
     "directions.",
     "tests/test_bench.py, BranchToNext"),
    ("docs/promises.md", f"{S['instructions tried']} instructions on {S['operand pairs']} pairs of operands each: all pairs of "
     f"{len(assembly.EXTREMES)} structured values and {assembly.RANDOM_PAIRS} random pairs from a fixed seed.",
     "ctcycles/assembly.py"),
    ("docs/promises.md", "at start address 0 modulo 4 and with memory that answers at once.", "results/operand/"),
    ("docs/promises.md", f"With the mode on, each of the {S['instructions tried']} instructions has one count on Ibex "
     "`opentitan` and on CV32E40S.", f"{NUMBERS}, instructions with more than one count"),
    ("docs/promises.md", f"Of the {S['instructions tried']} instructions, each one on the Zkt list has one count on every "
     "core, except `mulh` and `mulhsu` on Hazard3 without its fast multiplier, as its manual says.", "tests/test_report.py"),
    ("docs/promises.md", "With two bits per cycle the manual gives them 18 or 19 cycles (`instruction_timings.adoc`), and the "
     f"simulation {either(ON_HAZARD3)}.", "results/operand/hazard3-default.tsv, the manual at the pinned commit"),
    ("docs/promises.md", "The manual of Ibex gives a division {0} cycles for the divisor zero and {1} otherwise "
     "(`instruction_decode_execute.rst`), and so does the simulation of both configurations with the mode off. Its table of stall "
     "cycles says 1 and 37, where {2} and {3} would fit (`pipeline_details.rst`).".format(
         *ON_IBEX, *(n - 1 for n in ON_IBEX)), "results/operand/, the manual at the pinned commit"),
    ("docs/promises.md", f"{S['operand pairs']} pairs are a sample.", "ctcycles/assembly.py"),
    ("docs/promises.md", "With memory that answers at once and at start address 0 modulo 4, a call takes "
     f"{one_call('divide', 'ibex-opentitan', 'off')} cycles on Ibex `opentitan` with the mode off and always "
     f"{one_call('divide', 'ibex-opentitan', 'on')} with it on, on CV32E40S "
     f"with PC hardening {one_call('divide', 'cv32e40s', 'off')} and always {one_call('divide', 'cv32e40s', 'on')}.", "results/control/"),
    ("docs/promises.md", "On CV32E40S without PC hardening it takes "
     f"{one(one_call('misaligned-load', UNHARDENED, mode) for mode in ('off', 'on'))} cycles either way, because the `ret` right after "
     "the longer load takes one cycle less.", "results/control/, control.misaligned-load"),
    ("docs/promises.md", f"With slower instruction memory that serves one fetch at a time, and no cache, only the first one stays so. "
     f"The second goes to {with_slower_memory('equal-arms')} cycles for one, two and three extra cycles "
     "per fetch, on Ibex `opentitan` and on CV32E40S at start address 0 modulo 4.", "results/control/, control.branch-to-next, control.equal-arms"),
    ("docs/promises.md", "**`mul` and `mulhu`: proved for runs of any length**, by induction, for one and for two bits per "
     "cycle.", "results/formal.json"),
    ("docs/promises.md", "The solver returns two pairs of operands for each, and the simulated core takes a different time for "
     "them, too.", "tests/test_formal.py"),

    # ---- docs/proof.md
    ("docs/proof.md", "As long as both copies go on at the same instruction addresses and use the same data addresses, both ask the "
     "memories for the same things in the same cycles." if NO_DIFFERENCE_POSSIBLE else "NOT TRUE",
     "results/cores.json, results/cores_second.json, formal/cores/prove.py, formal/cores/second.py"),
    ("docs/proof.md", "Issue 2509 of Ibex, still open, is about a configuration with a third stage and without a branch target unit. With "
     "the mode on, a branch that waits for a load can cause an extra fetch there, and its address depends on the compared values.",
     "docs/sources.md, Documents"),
    ("docs/proof.md", "As a test of the method, the random runs described below were also made on one that is, and "
     f"{runs_of_the_proof('ibex-without-branch-target-unit', 'runs with a difference', 'runs')} show a difference.",
     "results/cores.json, ibex-without-branch-target-unit"),
    ("docs/proof.md", "For CV32E40S that includes the 31 registers of the program, for Ibex they lie outside of the circuit.",
     "results/statements/cv32e40s.txt, results/statements/ibex-opentitan.txt"),
    ("docs/proof.md", f"In {PROOF['cv32e40s']['random runs']['cycles'] // 10 ** 6} million cycles, "
     f"{runs_of_the_proof('ibex-opentitan-mode-off', 'runs with a difference', 'runs')} runs show a difference on Ibex and "
     f"{runs_of_the_proof('cv32e40s-mode-off', 'runs with a difference', 'runs')} on CV32E40S. With the mode on, random programs of the "
     f"same kind show none, although {runs_of_the_proof('ibex-opentitan', 'branches that went both ways')} branches on Ibex and "
     f"{runs_of_the_proof('cv32e40s', 'branches that went both ways')} on CV32E40S go one way in the first copy and the other way in the "
     "second." if not any(PROOF[name]["random runs"]["runs with a difference"] for name in PROVED) else "NOT TRUE", "results/cores.json"),

    # ---- docs/method.md
    ("docs/method.md", "serves one word at a time and takes 1 + N cycles for it, with N from 0 to 3. With N = 0 the core gets "
     "one word per cycle.", "bench/bench.cpp"),
    ("docs/method.md", "The port then accepts one in every cycle and answers each of them 1 + N cycles later. With N = 0 "
     "both are the same.", "bench/bench.cpp, tests/test_report.py"),
    ("docs/method.md", "bit 1 of `cpuctrl`", "ctcycles/cores.py"), ("docs/method.md", "bit 0 of `cpuctrl`", "ctcycles/cores.py"),
    ("docs/method.md", f"For a warm cache at least {cores.TARGETS['ibex-opentitan-warm-cache'].warm_up} more calls come first, in which "
     "every path has its turn.", "ctcycles/cores.py, ctcycles/measure.py, runs_of"),
    ("docs/method.md", "By then the cache has cleared itself, which takes 256 cycles after the reset",
     "rtl/ibex_icache.sv and rtl/ibex_pkg.sv in the source code of Ibex, one pair of lines in every cycle"),
    ("docs/method.md", f"{S['functions']} small functions written without a branch on a secret", "programs/corpus.json"),
    ("docs/method.md", "On Ibex `opentitan` and on CV32E40S it runs the corpus in all {} settings of settings.md.".format(
        one((len(SETTINGS), len({r["setting"] for r in rows("../crosscheck/results/verdicts.tsv")})))),
     "crosscheck/results/verdicts.tsv"),
    ("docs/method.md", f"That makes {S['builds']} builds.", "programs/corpus.json"),
    ("docs/method.md", f"With Zba, Zbb, Zbc and Zbs allowed (`rv32imc_zba_zbb_zbc_zbs`), the {S['builds that branch on a secret']} builds that "
     "branch on a secret hold the same machine code, while each of the four compilers changes some of the other builds.",
     "tools/make_corpus.py, compare_with_bits"),
    ("docs/method.md", f"The {S['builds']} builds hold {S['machine codes']} different ones, and the "
     f"{S['builds that branch on a secret']} builds that branch on a secret hold {S['machine codes that branch on a secret']}. "
     f"(They are {S['object files that branch on a secret']} object files, because some differ only in what is not code.)",
     NUMBERS),
    ("docs/method.md", "A function can begin at an address that is 0 or 2 modulo 4, and every code was measured at both. This gives "
     f"{S['cells']} cells of a code and a start, {S['cells that branch on a secret']} of them with a branch on a secret.", NUMBERS),
    ("docs/method.md", "An object file of clang 15.0.6 asks the linker for 0, but only the first function in it is sure to begin there. For "
     "2, its functions were compiled into sections of their own, which gives the same code.", "tools/make_corpus.py, build_one"),
    ("docs/method.md", f"In {ADDRESSES['codes']} of the {MAIN['codes']} codes, which are {ADDRESSES['builds']} of the "
     f"{S['builds that branch on a secret']} builds, the sequence of data addresses depends on the secret.",
     f"{NUMBERS}, branching codes whose data addresses depend on the secret"),
    ("docs/method.md", "where 14 branches are each fixed by the one before. There all 16 values of the secret were run.",
     "tests/test_trace.py"),
    ("docs/method.md", "For random operands this happens about once in 2^32 calls.", "programs/corpus.json, ct_add128"),
    ("docs/method.md", "In `ct_frommsg_bits` the path depends on the top bits of four message bytes, and "
     f"{paths_of('ct_frommsg_bits')} of the {2 ** 4} patterns were run.", "tests/test_trace.py, results/corpus/ibex-opentitan.tsv"),
    ("docs/method.md", "index 0 is compared with index 15, and a message of zeros with a message of ones. In three codes of "
     "`ct_table_scan` both of these paths fall through equally often. There the difference is the count for index 15 minus the "
     "count for index 0.", "ctcycles/pairs.py"),
    ("docs/method.md", "In the main setting (that of the figure in the README) the pair compared has the largest difference of all, "
     "except in `ct_table_scan` of clang 15.0.6 at `O2` and `O3`, where it gives {}→{} and the largest is {}→{}.".format(
         *FIGURE["ct_table_scan.clang15-O2"], *LARGEST["ct_table_scan.clang15-O2"])
     if {name for name in FIGURE if tuple(map(abs, FIGURE[name])) != LARGEST[name]} == {"ct_table_scan.clang15-O2"} else "NOT TRUE",
     "results/corpus/ibex-opentitan.tsv, results/differences.tsv"),
    ("docs/method.md", f"By that rule each of the {MAIN['codes']} codes fails in both states of the mode",
     "tests/test_trace.py"),
)]


# ---------------------------------------------------------------- the check

# Numbers that are part of a name, an address or a unit and not a result.
NAMES = re.compile(r"""
    \bclang\ [\d.]+ | \d+\.\d+\.\d+ | \d+-bit | \d+\ bits\b | modulo\ 4 | Ubuntu\ [\d.]+
""", re.X)
NUMBER = re.compile(r"(?<![\w.-])[-+]?\d[\d,]*(?:\.\d+)?")

# Sentences of the README that claim nothing: the question, and those that only point to a place.
POINTERS = ("Constant-time C, compiled by clang for a RISC-V core with a mode for data-independent timing: when does the mode hide "
            "a branch on a secret, and when does it expose it?",
            "docs/repairs.md has the prices.",
            "The top of the Makefile lists the other commands and what they need.",
            "docs/your-function.md shows how to look at a function of your own.",
            "docs/claims.md names the evidence for the statements and numbers on this page.",
            "docs/sources.md has more.", "MIT (LICENSE).",
            "To cite: CITATION.cff.")


def flat(text):
    return " ".join(text.split())


def without_links(text):
    """The text as a reader sees it: a link is its words, and a badge is a picture."""
    text = re.sub(r"^\[!\[.*$", "", text, flags=re.M)
    return re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)


def without_code(text):
    return re.sub(r"```.*?```", " ", text, flags=re.S)


def spans(text, pieces):
    """The parts of the text that these pieces cover."""
    out = []
    for piece in map(flat, pieces):
        start = text.find(piece)
        while start >= 0:
            out.append((start, start + len(piece)))
            start = text.find(piece, start + 1)
    return out


def inside(start, end, covered):
    return any(a <= start and end <= b for a, b in covered)


def check_file(name, problems):
    raw = without_links((ROOT / name).read_text())
    text = flat(raw)
    pieces = [without_links(c.text) for c in CLAIMS if c.file == name]
    tables = [make() for (file, _), make in TABLES.items() if file == name]
    problems += [f"{name}: not found: {piece}" for piece in pieces if flat(piece) not in text]
    problems += [f"{name}: this table is not the one of the results:\n{table}" for table in tables if table not in raw]
    # Numbers are searched outside code, links and the numbering of lists, against the claims and tables.
    prose = flat(re.sub(r"^\d+\. ", "", without_code(raw), flags=re.M))
    covered = spans(prose, pieces + tables) + [m.span() for m in NAMES.finditer(prose)] + [
        m.span() for m in re.finditer(r"`[^`]*`|<picture>|</?(?:source|img)[^>]*(?=alt=)|https?://\S+", prose)]
    for match in NUMBER.finditer(prose):
        if not inside(*match.span(), covered):
            around = prose[max(0, match.start() - 40):match.end() + 30]
            problems.append(f"{name}: a number without a claim: {match.group()} in ...{around}...")


def check_sentences(problems):
    """Every sentence in the text of the README, without the section Layout, has to be a claim or a pointer."""
    raw = without_links(without_code((ROOT / "README.md").read_text()))
    raw = re.sub(r'<picture>.*?alt="([^"]*)".*?</picture>', r"\1", raw, flags=re.S)  # a reader may get the picture as text
    problems += [f"README.md: not found: {pointer}" for pointer in POINTERS if pointer not in flat(raw.replace("**", ""))]
    known = [flat(without_links(c.text)) for c in CLAIMS if c.file == "README.md"]
    layout = raw.index("## Layout")
    for block in re.split(r"\n\s*\n|\n(?=- )", raw[:layout] + raw[raw.index("## Licence"):]):
        block = flat(block)
        if not block or block.startswith(("#", "|")):
            continue
        rest = re.sub(r"\*\*|^- ", "", block)
        for piece in sorted([k.replace("**", "") for k in known] + list(POINTERS), key=len, reverse=True):
            rest = rest.replace(piece, " ")
        rest = re.sub(r"\b(?:Answer\.|For firmware:|On these cores\.|On other processors\.|Compilers\.)", " ", rest)
        if re.search(r"\w", rest):
            problems.append(f"README.md: a sentence without a claim: {flat(rest)}")


def linked(evidence):
    """The evidence with its files and folders as links from docs/."""
    def link(match):
        name, place = match[0], ROOT / match[0]
        known = place.is_file() or name.endswith("/") and place.is_dir()
        return f"[{name}]({os.path.relpath(place, ROOT / 'docs')})" if known else name
    return re.sub(r"[\w./-]*\w/?", link, evidence)


def list_of_claims():
    """A list and no table, because a phone does not show the end of a wide table."""
    lines = ["# Claims and their evidence", "",
             "Every claim is in the file named above it, word for word. Most measured numbers in the claims are filled in from the results. "
             "`python3 tools/check_claims.py` checks this and the tables, and that these files hold no other number in digits, except in code, in "
             "names, in versions and in units. The script also writes this list. After the name of a file comes the place in "
             "it that is meant, such as a heading, a key, a test or a function.", ""]
    for name in dict.fromkeys(c.file for c in CLAIMS):
        lines += [f"## {name}", ""]
        lines += [f"- {flat(without_links(c.text)).replace('**', '')}\n  - Evidence: {linked(c.evidence)}"
                  for c in CLAIMS if c.file == name]
        lines += [f"- The table \"{table}\"\n  - Evidence: {linked(evidence)}"
                  for (file, table), evidence in TABLE_EVIDENCE.items() if file == name]
        lines.append("")
    return "\n".join(lines)


TABLE_EVIDENCE = {
    ("docs/rule.md", "one function, step by step"): "ctcycles/rule.py, results/corpus/ibex-opentitan.tsv",
    ("docs/rule.md", "cost of the other instructions"): "ctcycles/rule.py, results/cost/",
    ("docs/rule.md", "cost of a branch"): "ctcycles/rule.py, results/cost/, results/sweep/",
    ("docs/rule.md", "place of the arms"): "results/arms/",
    ("docs/rule.md", "how well they predict"): "results/predictions.tsv",
    ("README.md", "other settings"): "results/summary.json, start 0 by setting, start 2 by setting",
    ("README.md", "branch plus move"): "ctcycles/rule.py, results/cost/",
    ("README.md", "what removes the difference"): "results/repairs.tsv",
    **{("docs/settings.md", f"{name}{start}"): "results/corpus/" for start in ("", ", code at 2") for name in GRIDS},
    ("docs/proof.md", "the two cores"): "results/cores.json, results/statements/",
    ("docs/settings.md", "cores without a mode"): "results/verdicts.tsv",
    ("docs/settings.md", "random dummy instructions"): "results/dummies.tsv",
    ("docs/settings.md", "the functions"): "results/summary.json, main result by function",
    ("docs/settings.md", "the compiler"): "results/summary.json, main result by compiler",
    ("docs/settings.md", "path and time"): "results/verdicts.tsv", ("docs/repairs.md", "what a repair does"): "results/repairs.tsv",
    ("docs/repairs.md", "what a repair costs"): "results/repairs.tsv", ("docs/promises.md", "what was measured"): "results/operand/",
    ("docs/promises.md", "controls on Ibex"): "results/control/",
    ("docs/promises.md", "controls on CV32E40S"): "results/control/"}
LIST = ROOT / "docs/claims.md"


def main():
    if "--tables" in sys.argv:
        for (file, name), make in TABLES.items():
            print(f"{file}, {name}\n{make()}\n")
        return 0
    if "--write" in sys.argv:
        LIST.write_text(list_of_claims())
    problems = []
    for name in dict.fromkeys([c.file for c in CLAIMS] + [file for file, _ in TABLES]):
        check_file(name, problems)
    check_sentences(problems)
    if not LIST.exists() or LIST.read_text() != list_of_claims():
        problems.append("docs/claims.md is not up to date, run tools/check_claims.py --write")
    for problem in problems:
        print(problem)
    print(f"{len(CLAIMS)} claims and {len(TABLES)} tables, {len(problems)} problems")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
