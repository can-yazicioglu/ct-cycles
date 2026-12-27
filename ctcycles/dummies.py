"""The timing mode of Ibex together with its random dummy instructions.

Ibex `opentitan` can put dummy instructions between the real ones, at random places. Then the same call can take another time each
time. This runs two paths of every code of the corpus that branches on a secret many times, in the setting of the main result, with
the highest and the lowest rate of dummy instructions. It asks by how much the mean times of the paths differ, and how often the
time of one call gives the path away. The last program is a row of two arms that take the same time without dummy instructions.

A run begins with a reset and a seed for the random numbers. Two calls of the first path come first, so that the core is in the
same state whichever path is next. The third call counts. Both paths run with the same seeds. So the same dummy instructions come
at the same places as long as both paths execute the same, and they cancel out in the difference.

Writes results/dummies.tsv: the mean time of the path on which more branches fall through, the mean of the differences, its standard
error, the guesses that were right, and the sum of the first 20 differences, with which a test repeats a part.
Usage: python3 -m ctcycles.dummies [--check]
"""
import argparse
import os
import random
import statistics
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from . import bench, cores, measure, pairs, programs, report

TARGET = "ibex-opentitan"
TIMING_MODE, DUMMIES = 0b10, 0b100
MASKS = (0b000, 0b111)  # a dummy instruction after 0 to 3 real ones, and after 0 to 31
SEEDS, SAMPLE = 1000, 20
TABLE = programs.ROOT / "results/dummies.tsv"
HEAD = ["program", "start", "more", "call", "on"] + [f"{mask:03b}.{column}" for mask in MASKS
                                                      for column in ("call", "mean", "error", "guess", f"first{SAMPLE}")]


def simulate(cell, bits, seeds):
    """The cycles of a call with every seed, on the path on which more branches fall through and on the other one."""
    pair = pairs.pair_of(cell)
    paths = pair.falls_through, pair.jumps
    cases = [next(case for case in cell.function.inputs if case.name == path.inputs[0]) for path in paths]
    runs = [(cases[0], cases[0], case) for _ in seeds for case in cases]
    text = bench.job(bench.load_guests()["ibex-seeded"], [(cell.program, cell.start, runs)], [s for s in seeds for _ in cases])
    words = [str(cores.build(cores.TARGETS[TARGET].model)), "--mode", hex(bits)]
    last = [outcome.calls[-1] for outcome in
            bench.simulate(cell.program.name, words, text, bits | cores.TARGETS[TARGET].reads_back)]
    times = last[::2], last[1::2]
    for path, calls in zip(paths, times):  # the core does not report dummy instructions as executed
        if {call.path_hash for call in calls} != {bench.path_hash(step.instruction.address for step in path.steps)}:
            raise SystemExit(f"{cell.program.name}: the core did not follow the path of the model")
    return [[call.cycles for call in calls] for calls in times]


def with_dummies(cell, mask, count=SEEDS):
    """The same with dummy instructions, for the first of the seeds of this program."""
    seeds = random.Random(f"{cell.program.name} {mask}").sample(range(1, 2 ** 32), SEEDS)[:count]
    return simulate(cell, TIMING_MODE | DUMMIES | mask << 3, seeds)


def right_guesses(first, second):
    """How many of 100 guesses name the right path, if a guess sees the time of one call. It says the path that took this time more
    often in the half of the seeds from which it has learnt, or the nearest time that is known. The other half tries it."""
    half, right = len(first) // 2, 0
    for known, tried in ((slice(half), slice(half, None)), (slice(half, None), slice(half))):
        lead = Counter(first[known])
        lead.subtract(second[known])
        for sign, times in ((1, first[tried]), (-1, second[tried])):
            for time in times:
                says = sign * lead[min(lead, key=lambda t: (abs(t - time), t))]
                right += 1 if says > 0 else 0.5 if says == 0 else 0
    return 100 * right / (len(first) + len(second))


def row(cell):
    """One line of the table. A difference is the path on which more branches fall through, minus the other one."""
    pair = pairs.pair_of(cell)
    (first,), (second,) = simulate(cell, TIMING_MODE, [1])  # without dummy instructions the seed does nothing
    fields = [cell.program.name, cell.start, len(pair.falls_through.steps) - len(pair.jumps.steps), first, first - second]
    for mask in MASKS:
        times = with_dummies(cell, mask)
        differences = [first - second for first, second in zip(*times)]
        fields += [f"{statistics.fmean(times[0]):.1f}", f"{statistics.fmean(differences):.2f}",
                   f"{statistics.stdev(differences) / SEEDS ** 0.5:.2f}", f"{right_guesses(*times):.1f}", sum(differences[:SAMPLE])]
    return list(map(str, fields))


def cells():
    return [*report.branching(0), *measure.cells_of("row")]


def table(workers):
    with ThreadPoolExecutor(workers) as pool:
        return [HEAD, *pool.map(row, cells())]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="compare with the committed table, write nothing")
    parser.add_argument("--workers", type=int, default=os.cpu_count(), help="simulators that run at the same time")
    options = parser.parse_args()
    text = "".join("\t".join(line) + "\n" for line in table(options.workers))
    if not options.check:
        TABLE.write_text(text)
        return 0
    same = text == TABLE.read_text()
    print(f"results/{TABLE.name}: {'identical' if same else 'DIFFERENT'}")
    return not same


if __name__ == "__main__":
    sys.exit(main())
