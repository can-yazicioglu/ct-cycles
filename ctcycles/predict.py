"""Hold the predictions of rule.py and fetch.py against the measured counts.

Writes results/predictions.tsv. A row is one rule on one group of programs, on one target in one
setting: how many counts it predicted, how many of them are wrong, and for which programs, or for
how many if they are more than three. rule.py speaks about memory that answers at once, fetch.py
about every speed. Neither knows fetches that overlap, slower data memory or a cache.

Usage: python3 -m ctcycles.predict [--check]
"""
import argparse
import sys

from . import bench, cores, fetch, measure, rule

GROUPS = ("cost", "sweep", "operand", "arms", "random", "control", "corpus", "barrier", "repair")
OUTPUT = measure.RESULTS / "predictions.tsv"


def by_costs(target, costs, wait, path, code, guest):
    return rule.predict(path.steps, costs)


RULES = {"costs": (by_costs, (0,)), "fetch": (fetch.predict, measure.WAITS)}


def cells_to_predict(group):
    """The cells of a group. Some variants with a value barrier have the machine code of a plain
    build. They are left out, because they would count the corpus twice."""
    cells = measure.cells_of(group)
    if group != "barrier":
        return cells
    corpus = {code for cell in measure.cells_of("corpus") for code in cell.program.code.values()}
    return [cell for cell in cells if cell.program.code[cell.start] not in corpus]


def compare(predict, measured, target, mode, wait, cells, guest):
    """The number of predicted counts, and the program of each wrong one."""
    predicted, missed = 0, []
    for cell in cells:
        for path in cell.paths:
            key = cell.program.name, cell.start, path.number
            if key not in measured:
                continue  # the core cannot run it, see Target.misaligned_loads
            try:
                count = predict(target, rule.COSTS[target, mode], wait, path, cell.program.code[cell.start], guest)
            except rule.NoFixedCost:
                continue
            predicted += 1
            if any(cycles != count for cycles in measured[key][mode, wait]):
                missed.append(cell.program.name)
    return predicted, missed


def table():
    guests = bench.load_guests()
    rows = [("rule", "group", "target", "mode", "wait", "predicted", "missed", "programs")]
    for group in GROUPS:
        cells = cells_to_predict(group)
        tables = {target: measure.load(group, target) for target, _ in rule.COSTS}
        for name, (predict, waits) in RULES.items():
            for target, mode in rule.COSTS:
                guest = guests[cores.MODELS[cores.TARGETS[target].model].guest]
                for wait in (w for w in waits if w in measure.WAITS_OF[group]):
                    predicted, missed = compare(predict, tables[target], target, mode, wait, cells, guest)
                    rows.append((name, group, target, mode, wait, predicted, len(missed),
                                 " ".join(sorted(set(missed))) if len(set(missed)) <= 3 else
                                 f"{len(set(missed))} programs"))
    return "\n".join("\t".join(map(str, row)) for row in rows) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the committed table")
    options = parser.parse_args()
    print("predicting the counts, which takes about a minute", file=sys.stderr, flush=True)
    text = table()
    if not options.check:
        OUTPUT.write_text(text)
        print(text, end="")
        return 0
    committed = OUTPUT.read_text()
    for line in sorted(set(text.splitlines()) - set(committed.splitlines())):
        print(line)
    print(f"predictions: {'identical' if text == committed else 'DIFFERENT'}")
    return text != committed


if __name__ == "__main__":
    sys.exit(main())
