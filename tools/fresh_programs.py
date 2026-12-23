#!/usr/bin/env python3
"""Draw new random programs, measure them and compare every count with both rules.

The random programs in programs/ come from one seed. Another seed gives programs that nothing in this
repository has seen. The rule of rule.py is tried where memory answers at once, the replay of fetch.py
at every memory speed. Fails if one of them misses a count, except the first on the core with a branch
predictor, which it does not know.

Needs clang-18 as well as the simulator. Usage: python3 tools/fresh_programs.py SEED [--count 20]
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ctcycles import assembly, bench, cores, measure, predict, rule  # noqa: E402
import make_assembly  # noqa: E402


WITH_PREDICTOR = "hazard3-default"


def compare(cells, target, workers):
    """{rule: [counts, wrong ones]} for these programs on one target."""
    # With the branch predictor a loop can take turns between two times and never settle. The replay knows them.
    columns = measure.measure(cells, target, measure.WAITS, workers, settled=target != WITH_PREDICTOR)
    by_path = {key: {setting: column[key] for setting, column in columns.items()} for key in next(iter(columns.values()))}
    guest = bench.load_guests()[cores.MODELS[cores.TARGETS[target].model].guest]
    out = {}
    for name, (function, waits) in predict.RULES.items():
        found = [predict.compare(function, by_path, target, mode, wait, cells, guest)
                 for mode in cores.TARGETS[target].modes for wait in waits]
        out[name] = [sum(predicted for predicted, _ in found), sum(len(missed) for _, missed in found)]
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("seed", type=int)
    parser.add_argument("--count", type=int, default=20, help="how many programs")
    options = parser.parse_args()
    entries = assembly.random_programs(options.seed, options.count)
    cells = measure.cells_from(make_assembly.group_of_programs("random", entries), assembly.functions())
    status = 0
    print(f"{'':24} {'simple rule':>18} {'replay':>18}")
    for target in dict.fromkeys(target for target, _ in rule.COSTS):
        found = compare(cells, target, os.cpu_count())
        shown = [f"{wrong} of {total:,} wrong" for total, wrong in (found["costs"], found["fetch"])]
        print(f"{target:24} {shown[0]:>18} {shown[1]:>18}", flush=True)
        status |= found["fetch"][1] > 0 or found["costs"][1] > 0 and target != WITH_PREDICTOR
    print(f"The simple rule does not know the branch predictor of {WITH_PREDICTOR}.")
    return status


if __name__ == "__main__":
    sys.exit(main())
