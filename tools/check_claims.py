#!/usr/bin/env python3
"""Compare the README and the pages in docs/ with the results they speak about.

A claim is a piece of text that has to stand in a file, word for word. Its numbers are filled in
from results/, so a sentence with an old number is not found any more. Three things are checked:
  1. every claim and every table below is found in its file,
  2. every number in these files lies inside a claim or is in the list of names and versions,
  3. every sentence of the README lies inside a claim.
docs/claims.md is the list of all claims with the place of their evidence. This script writes it.

Usage: python3 tools/check_claims.py            check
       python3 tools/check_claims.py --write    write docs/claims.md
       python3 tools/check_claims.py --tables   print the tables
"""
import json
import re
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ctcycles import assembly, rule  # noqa: E402
import plant_faults  # noqa: E402

RESULTS = ROOT / "results"
S = json.loads((RESULTS / "summary.json").read_text())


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

def setting(target, wait, call="any"):
    return S["start 0 by setting"][f"{target}, {wait} wait states, call {call}"]


def setting_row(name, target, wait, call="any"):
    found = setting(target, wait, call)
    return [name, found["differ off"], found["differ on"], found.get("exposed", 0), found.get("hidden", 0)]


SETTING_HEAD = ["Setting", "Time differs, mode off", "Time differs, mode on", "Appears", "Disappears"]


def off_to_on(off, on):
    return f"{off} → {on}"


def readme_settings():
    """Few and narrow columns, because a phone shows no more."""
    rows = [setting_row("Ibex, as above", "ibex-opentitan", 0),
            setting_row("Ibex, 1 extra cycle per fetch", "ibex-opentitan", 1),
            setting_row("Ibex, 3 extra cycles", "ibex-opentitan", 3),
            setting_row("Ibex, 1 extra cycle, warm cache", "ibex-opentitan-cache", 1, 2),
            setting_row("CV32E40S as after reset", "cv32e40s", 0),
            setting_row("CV32E40S without PC hardening", "cv32e40s-unhardened-pc", 0)]
    return markdown(["Setting", "Off → on", "Exposed", "Hidden"],
                    [[name, off_to_on(off, on), exposed, hidden] for name, off, on, exposed, hidden in rows])


def all_settings():
    extra = ("no extra cycle", "1 extra cycle per fetch", "2 extra cycles", "3 extra cycles")
    body = []
    for name, target, call in (("Ibex `opentitan`", "ibex-opentitan", "any"),
                               ("Ibex `opentitan` with a cold cache", "ibex-opentitan-cache", 1),
                               ("Ibex `opentitan` with a warm cache", "ibex-opentitan-cache", 2),
                               ("CV32E40S", "cv32e40s", "any"),
                               ("CV32E40S without PC hardening", "cv32e40s-unhardened-pc", "any")):
        body += [setting_row(f"{name}, {speed}", target, wait, call) for wait, speed in enumerate(extra)]
    return markdown(SETTING_HEAD, body)


def cores_without_a_mode():
    names = {"ibex-small": "Ibex `small`", "hazard3-parameters": "Hazard3 without a branch predictor",
             "hazard3-default": "Hazard3 with a branch predictor, second call"}
    found = {(r["target"], r["wait"]): r["path and cycles"] for r in rows("verdicts.tsv") if r["call"] != "1"}
    return markdown(["Core", "no extra cycle", "1 extra cycle", "2 extra cycles", "3 extra cycles"],
                    [[name] + [found[target, str(wait)] for wait in range(4)] for target, name in names.items()])


def cells_table():
    names = {"ibex-small": "Ibex `small`", "ibex-opentitan": "Ibex `opentitan`", "cv32e40s": "CV32E40S",
             "cv32e40s-unhardened-pc": "CV32E40S without PC hardening",
             "hazard3-parameters": "Hazard3 without a branch predictor"}
    body = [[names[r["target"]] + ("" if r["mode"] == "none" else f", mode {r['mode']}"),
             r["path and cycles"], r["only path"], r["only cycles"], r["neither"]]
            for r in rows("verdicts.tsv") if r["target"] in names and r["wait"] == "0"]
    return markdown(["Core", "Path and cycles depend on the secret", "Only the path", "Only the cycles", "Neither"], body)


def signed(value):
    return f"{value:+g}" if value else "0"


def spread(least_median_most):
    least, median, most = least_median_most
    return signed(median) if least == most else f"{signed(median)} ({signed(least)} to {signed(most)})"


REPAIR_NAMES = {
    "plain": "as compiled", "asm_barrier": "empty barrier", "asm_volatile_barrier": "empty `volatile` barrier",
    "volatile_barrier": "XOR with a volatile zero", "barrier_before": "`ct_add128`, barrier before the comparison",
    "logic": "`ct_add128`, carry by logic operations", "halves": "`ct_add128`, added in 32-bit halves"}


def repair_row(variant):
    found = S["repairs, start 0"][variant]
    price = ["", ""] if variant == "plain" else [spread(found[key]) for key in ("cycles", "bytes")]
    return [REPAIR_NAMES[variant], f"{found['still branch']} of {found['builds']}", found["differ off"],
            found["differ on"], *price]


REPAIR_HEAD = ["What is done", "Still branches on the secret", "Time differs, mode off", "Time differs, mode on",
               "Cycles", "Bytes"]


def readme_repairs():
    names = {"plain": "as compiled", "asm_barrier": "value barrier in the source",
             "halves": "sum in 32-bit halves"}
    body = []
    for variant, name in names.items():
        found = S["repairs, start 0"][variant]
        body.append([name, f"{found['still branch']} of {found['builds']}",
                     off_to_on(found["differ off"], found["differ on"]),
                     "" if variant == "plain" else signed(found["cycles"][1])])
    return markdown(["What is done", "Builds that still branch", "Time differs, off → on", "Cycles, median"], body)


def all_repairs():
    return markdown(REPAIR_HEAD, [repair_row(variant) for variant in REPAIR_NAMES])


OPERAND_TARGETS = {"ibex-small none": "Ibex `small`", "ibex-opentitan off": "Ibex `opentitan`, mode off",
                   "ibex-opentitan on": "Ibex `opentitan`, mode on", "cv32e40s off": "CV32E40S, mode off",
                   "cv32e40s on": "CV32E40S, mode on", "hazard3-default none": "Hazard3 with a fast multiplier",
                   "hazard3-parameters none": "Hazard3 without one"}


def operands():
    """Instructions with the same range share a cell."""
    body = []
    for key, name in OPERAND_TARGETS.items():
        by_range = {}
        for instruction, span in S["instructions with more than one count"][key].items():
            group = "branches" if instruction.startswith(("b", "c.b")) else f"`{instruction}`"
            by_range.setdefault(tuple(span), []).append(group)
        text = ", ".join(f"{' '.join(dict.fromkeys(names))} {least} to {most}"
                         for (least, most), names in by_range.items())
        body.append([name, text or "none"])
    return markdown(["Core", "Instructions with more than one count"], body)


CONTROLS = {
    "branch-to-next": "branch to the next instruction", "equal-arms": "two arms with the same work",
    "padded-for-one": "padded for one cycle more", "padded-for-two": "padded for two cycles more",
    "padded-with-a-branch": "padded with a branch that is always taken"}


def control_counts(target, name):
    """The counts of the two paths by mode, the path that falls through first."""
    table = {r["path"]: r for r in rows(f"control/{target}.tsv")
             if r["program"] == f"control.{name}" and r["start"] == "0"}
    # The first input is the secret 0, which takes the branch.
    return {mode.split(".")[0]: (table["1"][mode], table["0"][mode])
            for mode in table["0"] if mode.endswith(".0")}


def controls():
    columns = {"ibex-small": "Ibex `small`", "ibex-opentitan": "Ibex `opentitan`", "cv32e40s": "CV32E40S",
               "cv32e40s-unhardened-pc": "CV32E40S without PC hardening"}
    body = [[text] + [", then ".join(f"{a} and {b}" for a, b in control_counts(target, name).values())
                      for target in columns] for name, text in CONTROLS.items()]
    return markdown(["Control", *columns.values()], body)


COST_COLUMNS = {
    "Ibex `small`": (("ibex-small", "none"),),
    "Ibex `opentitan` off, on": (("ibex-opentitan", "off"), ("ibex-opentitan", "on")),
    "CV32E40S off, on": (("cv32e40s", "off"), ("cv32e40s", "on")),
    "CV32E40S without PC hardening off, on": (("cv32e40s-unhardened-pc", "off"), ("cv32e40s-unhardened-pc", "on")),
    "Hazard3": (("hazard3-parameters", "none"),)}
COST_ROWS = {"Arithmetic": "alu", "Load": "load", "Next instruction needs the loaded value": "load_use",
             "Store": "store", "Jump": "jump", "Branch, taken": "taken", "Branch, falls through": "untaken"}


def costs():
    def cell(field, settings):
        values = [getattr(rule.COSTS[key], field) for key in settings]
        return ", ".join(signed(v) if field == "load_use" else str(v) for v in values)
    return markdown(["Cycles", *COST_COLUMNS], [
        [name, *(cell(field, settings) for settings in COST_COLUMNS.values())] for name, field in COST_ROWS.items()])


PROGRAM_GROUPS = {"corpus": "Corpus", "barrier": "Corpus with value barriers", "repair": "Other ways to write `ct_add128`",
                  "cost": "Single instructions", "sweep": "Sweep", "control": "Controls"}


def wrong(name):
    predicted, missed = S["predictions"][name]
    return f"{missed} of {predicted:,} wrong"


def predictions():
    return markdown(["Programs", "Simple rule, memory answers at once", "Replay, 0 to 3 extra cycles per fetch"],
                    [[text, wrong(f"costs {group}"), wrong(f"fetch {group}")] for group, text in PROGRAM_GROUPS.items()])


TABLES = {
    ("docs/rule.md", "costs"): costs, ("docs/rule.md", "predictions"): predictions,
    ("README.md", "readme_settings"): readme_settings, ("README.md", "readme_repairs"): readme_repairs,
    ("docs/settings.md", "settings"): all_settings, ("docs/settings.md", "nomode"): cores_without_a_mode,
    ("docs/settings.md", "cells"): cells_table, ("docs/repairs.md", "repairs"): all_repairs,
    ("docs/promises.md", "operands"): operands, ("docs/promises.md", "controls"): controls,
}


# ---------------------------------------------------------------- claims

MAIN, PREDICTED = S["main result"], S["predictions"]
REPAIRED, REPAIRED_AT_2 = S["repairs, start 0"], S["repairs, start 2"]
ZEROES = MAIN["codes"] - MAIN["differ off"]
COMPILED = [PREDICTED[f"fetch {group}"] for group in ("corpus", "barrier", "repair")]
DIVISION = {target: rows(f"control/{target}.tsv") for target in ("ibex-opentitan", "cv32e40s")}
NUMBERS = "results/summary.json"
WARM = S["cells with the differences of the main setting, warm cache"]
COLD = [setting("ibex-opentitan-cache", wait, 1)["differ off"] for wait in range(4)]
START = S["start address"]["ibex-opentitan, 0 wait states"]
BARRIER = REPAIRED["asm_barrier"]
SKIPS = S["codes whose branches skip"]["exposed"]
EXPOSED = S["main result in builds and functions"]["exposed"]
ORIGIN, DECISIONS = rows("origin.tsv"), "decisions in intermediate code"


def division(target, mode):
    row = next(r for r in DIVISION[target] if r["program"] == "control.divide" and r["start"] == "0")
    counts = [int(n) for n in row[f"{mode}.0"].split(",")]
    return f"{min(counts)} to {max(counts)}" if len(counts) > 1 else str(counts[0])


def second_counts():
    """The number of counts in the tables of the second way: one per line, core and mode."""
    tables = [path.read_text().splitlines() for path in (ROOT / "crosscheck/results").glob("counts*.tsv")]
    return sum((len(lines) - 1) * (len(lines[0].split("\t")) - 3) for lines in tables)


CLAIMS = [Claim(*c) for c in (
    # ---- README.md
    ("README.md", "Constant-time C, a compiler and a RISC-V core with a timing mode. When does the mode hide a branch on a "
     "secret, and when does it expose it?", "the question"),
    ("README.md", "Compilers sometimes turn constant-time C back into a branch on the secret.", "docs/sources.md, Compilers"),
    ("README.md", f"constant-time-mcu found this in {S['builds that branch on a secret']} of {S['builds']} RV32IMC builds of "
     f"{S['functions']} small functions.", f"{NUMBERS}, and the results of constant-time-mcu"),
    ("README.md", "Some RISC-V cores have a mode in which a branch costs the same whether it is taken or not.",
     "docs/promises.md, In their own words"),
    ("README.md", "This repository runs the builds on the public source code of such cores and counts every cycle. The "
     f"{S['builds that branch on a secret']} with a branch are {MAIN['codes']} different machine codes.", f"{NUMBERS}, docs/method.md"),
    ("README.md", "On Ibex in its `opentitan` configuration, with the cache off and memory that answers at once, the mode "
     f"exposes the branch in {MAIN['exposed']} of the {MAIN['codes']} codes and hides it in {MAIN['hidden']}. The "
     f"{MAIN['exposed']} codes take the same time for both secrets until the mode is switched on.", f"{NUMBERS}, main result"),
    ("README.md", "The mode does what its manual says: the branch itself costs the same either way. What shows is the "
     "instructions that the branch skips. With the mode off, the extra cost of a taken branch can happen to make up for "
     "them.", "docs/promises.md, docs/rule.md"),
    ("README.md", "Each line is one machine code. Its height is the extra time of the path on which the branch falls through, "
     "in cycles.", "ctcycles/pairs.py, tools/make_figure.py"),
    ("README.md", f"one line for each of {MAIN['codes']} machine codes", "results/differences.tsv"),
    ("README.md", f"{MAIN['exposed']} lines start at zero and end at 1 or 4 cycles. {MAIN['hidden']} lines end at zero.",
     "results/differences.tsv, tools/make_figure.py"),
    ("README.md", "clang often turns a select into a branch over one move.", "docs/rule.md, One function, step by step"),
    ("README.md", "With the mode off, skipping the move saves one cycle and the taken branch costs one more. Branch plus "
     "move, in cycles:",
     "docs/rule.md, The costs"),
    ("README.md", "The two paths took the same time by coincidence, and the mode ends the coincidence.", "docs/rule.md"),
    ("README.md", "That a fixed cost per branch cannot hide which instructions run is no surprise.", "docs/sources.md"),
    ("README.md", f"What matters in practice: in this setting a timing test with the mode off passes {ZEROES} of the {MAIN['codes']} "
     f"codes, and {MAIN['exposed']} of these fail once the mode is on. These {MAIN['exposed']} are {EXPOSED['builds']} of the "
     f"{S['builds that branch on a secret']} builds and come from {EXPOSED['functions']} functions.",
     f"{NUMBERS}, main result"),
    ("README.md", "A rule that knows only the executed instructions and a short list of costs predicts every count of the "
     "corpus at this memory speed, as long as there is no cache and no branch predictor.", "results/predictions.tsv, docs/rule.md"),
    ("README.md", f"In how many of the {MAIN['codes']} codes the time depends on the secret, with the mode off and on:",
     "results/differences.tsv"),
    ("README.md", "The mode never clears the table.", "results/differences.tsv"),
    ("README.md", f"It does help where its manual says so: a division by a secret takes {division('ibex-opentitan', 'off')} cycles with the mode off and "
     f"{division('ibex-opentitan', 'on')} with it on.", "results/control/ibex-opentitan.tsv, control.divide"),
    ("README.md", "A value barrier works where it hides the mask from the compiler. It does not work in the "
     f"{BARRIER['still branch']} builds of `ct_add128`, where the compiler itself builds the branch when it splits a 64-bit "
     "comparison.", "results/repairs.tsv, results/origin.tsv"),
    ("README.md", "Barrier and mode together hide this branch at one start address and not at another.",
     "results/repairs.tsv, ct_add128 with asm_barrier"),
    ("README.md", "Written as a sum in 32-bit halves, the function needs no comparison.", "repairs/add128_halves.c"),
    ("README.md", "treat a branch on a secret as an error in the binary, whatever the core promises. Hide the mask, compare "
     "nothing wider than a register, then read the machine code. Use the mode for division, and test in the state in which "
     "the product runs.", "docs/repairs.md, A rule for firmware"),
    ("README.md", "In every run the outputs have to be right, and the core has to execute exactly the instructions that a "
     "separate model of RV32IMC expects.", "ctcycles/bench.py, ctcycles/measure.py, tests/test_bench.py"),
    ("README.md", "Every branch on a secret was seen in both directions where that is possible.", "tests/test_trace.py"),
    ("README.md", "The rule never sees a count. Its version for slower memory predicts "
     f"{sum(predicted for predicted, _ in COMPILED):,} counts of the compiled programs. "
     + ("None is wrong." if not sum(missed for _, missed in COMPILED) else "SOME ARE WRONG."), "results/predictions.tsv"),
    ("README.md", "A second simulator with a second evaluation, which share no code with the first, give the same count in "
     f"all {second_counts():,} cases.", "crosscheck/compare.py"),
    ("README.md", "For the sequential multiplier of Hazard3 a proof covers all operands of `mul` and `mulhu`.",
     "formal/prove.py, results/formal.json"),
    ("README.md", f"{len(plant_faults.FAULTS)} planted faults, on every layer, are each caught by the check named for them.",
     "results/faults.tsv, python3 tools/plant_faults.py --table"),
    ("README.md", "On Ubuntu 24.04, in about a minute and without downloading a compiler:", "Makefile, demo"),
    ("README.md", "`make check` repeats the tests and compares every number on this page with the results. `make all` "
     "measures everything again.", "Makefile"),
    ("README.md", "This is a simulation of published source code with an ideal memory. It says nothing about finished chips, "
     "power, contention or fault attacks.", "docs/method.md"),
    ("README.md", "A difference in cycles is not an attack, and nothing was attacked.", "docs/method.md"),
    ("README.md", f"It covers {S['functions']} functions, four versions of clang, five levels and total cycles. It makes no "
     "statement about current libraries.", "docs/method.md, The programs"),
    ("README.md", "Deutschmann and others proved that the mode of Ibex makes a branch independent of its operands, and noted "
     "that it then allows balanced branches. The manual of CV32E40S lists every cost that the rule needs for that core. "
     "Dewald and others and Pouyanrad and others have the balance condition for processors with and without an extra cost "
     "for a taken branch. Architectural Mimicry balances code on RISC-V.", "docs/sources.md, Related work"),
    ("README.md", "The cores and the compilers are fetched, not copied, and keep their own licences (THIRD_PARTY.md).",
     "THIRD_PARTY.md"),

    # ---- docs/rule.md
    ("docs/rule.md", "| bit 0, branch taken | 2 | 3 | skipped | 9 | 10 |", "results/corpus/ibex-opentitan.tsv"),
    ("docs/rule.md", "| bit 1, falls through | 1 | 3 | 1 | 9 | 11 |", "results/corpus/ibex-opentitan.tsv"),
    ("docs/rule.md", "If the bit is 0, the branch is taken and skips one `mv`. If it is 1, the branch falls through and the "
     "`mv` runs.", "programs/corpus.json, ct_sel_and_or.clang18-O1"),
    ("docs/rule.md", f"In {SKIPS['one instruction']} of the {SKIPS['codes']} codes whose difference appears with the mode, "
     f"every branch on the secret skips exactly one instruction, and in {SKIPS['one move']} of these it is a move.",
     f"{NUMBERS}, codes whose branches skip"),
    ("docs/rule.md", "That cancels as long as both paths execute the same number of branches, which is the case for every "
     "pair of paths in the corpus.", "tests/test_trace.py"),
    ("docs/rule.md", f"Without its fast multiplier a `mul` takes {rule.COSTS['hazard3-parameters', 'none'].multiply} cycles, "
     "which was read off a small program.", "results/cost/hazard3-parameters.tsv"),
    ("docs/rule.md", "the programs `sweep.*` check branches over 0 to 8 instructions in every mix of widths and alignments.",
     "ctcycles/assembly.py"),
    ("docs/rule.md", "From two extra cycles per fetch on, every difference in the corpus is a whole number of fetches, as "
     "long as there is no cache.", f"{NUMBERS}, differences that are no whole number of fetches"),
    ("docs/rule.md", "With it, {1} of {0} counts of the corpus are wrong.".format(
        *PREDICTED["costs corpus with a branch predictor"]), "results/predictions.tsv"),
    ("docs/rule.md", f"Of the {S['barrier cells']} pairs of a barrier program and a start address, "
     f"{S['barrier cells that the corpus does not have']} hold machine code that the corpus does not have.", NUMBERS),

    # ---- docs/settings.md
    ("docs/settings.md", "code at an address that is 0 modulo 4.", "docs/method.md"),
    ("docs/settings.md", f"The {MAIN['codes']} machine codes that branch on a secret, at start address 0 modulo 4.", NUMBERS),
    ("docs/settings.md", f"In every row at least {min(v['differ on'] for v in S['start 0 by setting'].values())} of the "
     f"{MAIN['codes']} codes still differ with the mode on.", "results/differences.tsv"),
    ("docs/settings.md", f"With no extra cycles behind it {WARM['0']} of the {S['cells that branch on a secret']} cells below "
     "have the same two differences as without a cache, with one extra cycle all "
     f"{WARM['1']}.", f"{NUMBERS}, warm cache"),
    ("docs/settings.md", "Three codes show no difference in total time** as long as there is no cache and no branch predictor.",
     "tests/test_report.py"),
    ("docs/settings.md", f"In the first call between {min(COLD)} and {max(COLD)} of the {MAIN['codes']} codes differ with the "
     "mode off", "results/differences.tsv"),
    ("docs/settings.md", f"The same {S['cells that branch on a secret']} cells, counted by whether the cycles depend on the "
     "secret:", "results/verdicts.tsv"),
    ("docs/settings.md", "On Hazard3 a taken branch costs one cycle more, as on Ibex `opentitan` with the mode off. Without "
     "its branch predictor all differences are the same as there, at every memory speed.", "tests/test_report.py"),
    ("docs/settings.md", f"{START['codes']} of the {MAIN['codes']} codes can begin at an address that is 0 or 2 modulo 4.",
     f"{NUMBERS}, start address"),
    ("docs/settings.md", f"{START['other differences']} of the {START['codes']} have other differences at the other address on "
     f"Ibex `opentitan`. In {START['mode on, differ at one start only']} of them the time differs at one of the two addresses "
     "only while the mode is on.", f"{NUMBERS}, start address"),
    ("docs/settings.md", "The third column of numbers is zero in every setting that was measured.", "tests/test_report.py"),

    # ---- docs/repairs.md
    ("docs/repairs.md", f"The table covers the {REPAIRED['plain']['builds']} builds that branch on a secret, at start address 0 "
     "modulo 4.", "results/repairs.tsv"),
    ("docs/repairs.md", f"It removes the branch in {BARRIER['builds'] - BARRIER['still branch']} of {BARRIER['builds']} builds.",
     "results/repairs.tsv"),
    ("docs/repairs.md", f"from no cycle to {BARRIER['cycles'][2]} cycles more, {BARRIER['cycles'][1]:g} in the median.",
     "results/repairs.tsv, asm_barrier"),
    ("docs/repairs.md", f"with every barrier, in all {BARRIER['still branch']} builds.", "results/repairs.tsv"),
    ("docs/repairs.md", f"Its optimised intermediate code contains no branch and no select in any of the "
     f"{sum(r['variant'] == 'plain' for r in ORIGIN if r[DECISIONS] == '0')} builds", "results/origin.tsv"),
    ("docs/repairs.md", "With barrier and mode together the difference is gone at start address 0, and it is back in all "
     f"{REPAIRED_AT_2['asm_barrier']['differ on']} builds that can begin at 2.", "results/repairs.tsv"),
    ("docs/repairs.md", "All four compilers turn this into code without a branch at all five levels. It is "
     f"{-REPAIRED['halves']['cycles'][2]} cycles faster than the slower path of the original and never larger.",
     "results/repairs.tsv, results/origin.tsv"),
    ("docs/repairs.md", f"also works in all {REPAIRED['logic']['builds'] - REPAIRED['logic']['still branch']} builds and is "
     "slightly larger.", "results/repairs.tsv"),
    ("docs/repairs.md", "1. Treat", "the numbering of a list"), ("docs/repairs.md", "2. Put", "the numbering of a list"),
    ("docs/repairs.md", "3. Then", "the numbering of a list"), ("docs/repairs.md", "4. Switch", "the numbering of a list"),

    # ---- docs/promises.md
    ("docs/promises.md", f"{S['instructions tried']} instructions on {S['operand pairs']} pairs of operands each: all pairs of "
     f"{len(assembly.EXTREMES)} structured values and {assembly.RANDOM_PAIRS} random pairs from a fixed seed.",
     "ctcycles/assembly.py"),
    ("docs/promises.md", "at start address 0 modulo 4.", "results/operand/"),
    ("docs/promises.md", f"With the mode on, each of the {S['instructions tried']} instructions has one count on Ibex "
     "`opentitan` and on CV32E40S.", f"{NUMBERS}, instructions with more than one count"),
    ("docs/promises.md", "Every instruction of the Zkt list has one count on every core, except `mulh` and `mulhsu` on Hazard3 "
     "without its fast multiplier, as its manual says.", "tests/test_report.py"),
    ("docs/promises.md", f"{S['operand pairs']} pairs are a sample.", "ctcycles/assembly.py"),
    ("docs/promises.md", f"On Ibex `opentitan` it takes {division('ibex-opentitan', 'off')} cycles with the mode off and "
     f"{division('ibex-opentitan', 'on')} with it on, on CV32E40S {division('cv32e40s', 'off')} and "
     f"{division('cv32e40s', 'on')}.", "results/control/"),
    ("docs/promises.md", "**`mul` and `mulhu`: proved for runs of any length**, by induction, for one and for two bits per "
     "cycle.", "results/formal.json"),
    ("docs/promises.md", "The solver returns two pairs of operands for each, and the simulated core takes a different time for "
     "them, too.", "tests/test_formal.py"),

    # ---- docs/method.md
    ("docs/method.md", "serves one word at a time and takes 1 + N cycles for it, with N from 0 to 3. With N = 0 the core gets "
     "one word per cycle.", "bench/bench.cpp"),
    ("docs/method.md", "bit 1 of `cpuctrl`", "ctcycles/cores.py"), ("docs/method.md", "bit 0 of `cpuctrl`", "ctcycles/cores.py"),
    ("docs/method.md", f"{S['functions']} small functions written without a branch on a secret", "programs/corpus.json"),
    ("docs/method.md", f"That makes {S['builds']} builds.", "programs/corpus.json"),
    ("docs/method.md", f"The {S['builds']} builds hold {S['machine codes']} different ones, and the "
     f"{S['builds that branch on a secret']} builds that branch on a secret hold {S['machine codes that branch on a secret']}. "
     f"(They are {S['object files that branch on a secret']} object files, because some differ only in what is not code.)",
     NUMBERS),
    ("docs/method.md", "A code can begin at an address that is 0 or 2 modulo 4. Code from clang 15.0.6 asks for 0. This gives "
     f"{S['cells']} cells of a code and a start, {S['cells that branch on a secret']} of them with a branch on a secret.", NUMBERS),
    ("docs/method.md", "where an earlier branch already fixes the outcome of 14 later ones. There all 16 values of the secret "
     "were run.", "tests/test_trace.py"),
    ("docs/method.md", "There index 0 is compared with index 15, and a message of zeros with a message of ones.",
     "ctcycles/pairs.py"),
)]


# ---------------------------------------------------------------- the check

# Numbers that are part of a name, an address or a unit and not a result.
NAMES = re.compile(r"""
    \bclang\ [\d.]+ | \d+\.\d+\.\d+ | \bv?\d+\.\d+\b | \d+-bit | \d+\ bits\b | modulo\ 4 | Ubuntu\ [\d.]+
""", re.X)
NUMBER = re.compile(r"(?<![\w.-])\d[\d,]*(?:\.\d+)?(?![\w-])")

# Sentences of the README that only point to a place.
POINTERS = (
    "docs/rule.md has the costs, the limits of the rule and its version for slower memory.",
    "More settings, start addresses and cores without a mode are in docs/settings.md, the promises of each core in "
    "docs/promises.md.",
    "docs/repairs.md has the details.", "docs/sources.md names them all.", "MIT, see LICENSE.",
    "To cite this repository, use CITATION.cff.")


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
    # Numbers are searched outside code and links, against the claims and tables.
    prose = flat(without_code(raw))
    covered = spans(prose, pieces + tables) + [m.span() for m in NAMES.finditer(prose)] + [
        m.span() for m in re.finditer(r"`[^`]*`|<picture>|</?(?:source|img)[^>]*(?=alt=)|https?://\S+", prose)]
    for match in NUMBER.finditer(prose):
        if not inside(*match.span(), covered):
            around = prose[max(0, match.start() - 40):match.end() + 30]
            problems.append(f"{name}: a number without a claim: {match.group()} in ...{around}...")


def check_sentences(problems):
    """Every sentence of the README has to be a claim or a pointer."""
    raw = without_links(without_code((ROOT / "README.md").read_text()))
    raw = re.sub(r"<picture>.*?</picture>", " ", raw, flags=re.S)
    known = [flat(without_links(c.text)) for c in CLAIMS if c.file == "README.md"]
    layout = raw.index("## Layout")
    for block in re.split(r"\n\s*\n|\n(?=- )", raw[:layout] + raw[raw.index("## Licence"):]):
        block = flat(block)
        if not block or block.startswith(("#", "|")):
            continue
        rest = re.sub(r"\*\*|^- ", "", block)
        for piece in sorted([k.replace("**", "") for k in known] + list(POINTERS), key=len, reverse=True):
            rest = rest.replace(piece, " ")
        rest = rest.replace("Answer.", " ").replace("For firmware:", " ")
        if re.search(r"\w", rest):
            problems.append(f"README.md: a sentence without a claim: {flat(rest)}")


def list_of_claims():
    lines = ["# Claims and their evidence", "",
             "Every claim stands word for word in the file named above it, with its numbers filled in from the results. "
             "`python3 tools/check_claims.py` checks that, and that no other number stands in these files. The script "
             "also writes this list.", ""]
    for name in dict.fromkeys(c.file for c in CLAIMS):
        lines += [f"## {name}", "", "| Claim | Evidence |", "|---|---|"]
        lines += [f"| {flat(without_links(c.text)).replace('|', chr(92) + '|')} | {c.evidence} |"
                  for c in CLAIMS if c.file == name]
        lines += [f"| The table \"{table}\" | {evidence} |" for (file, table), evidence in TABLE_EVIDENCE.items() if file == name]
        lines.append("")
    return "\n".join(lines)


TABLE_EVIDENCE = {
    ("docs/rule.md", "costs"): "ctcycles/rule.py, results/cost/",
    ("docs/rule.md", "predictions"): "results/predictions.tsv",
    ("README.md", "readme_settings"): "results/differences.tsv", ("README.md", "readme_repairs"): "results/repairs.tsv",
    ("docs/settings.md", "settings"): "results/differences.tsv", ("docs/settings.md", "nomode"): "results/verdicts.tsv",
    ("docs/settings.md", "cells"): "results/verdicts.tsv", ("docs/repairs.md", "repairs"): "results/repairs.tsv",
    ("docs/promises.md", "operands"): "results/operand/", ("docs/promises.md", "controls"): "results/control/"}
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
