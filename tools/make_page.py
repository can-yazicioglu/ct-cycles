#!/usr/bin/env python3
"""Write the data of the interactive page: two paths of every code that branches on a secret, cycle by
cycle and at both start addresses, and of two small programs with equal arms.

The page shows for each step of a path when it begins. These times come from the replay in
ctcycles/fetch.py. The total of every path is the measured one, and the replay has to agree with it.

Usage: python3 tools/make_page.py [--check]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ctcycles import bench, cores, fetch, listing, measure, pairs, report, rule  # noqa: E402

OUTPUT = ROOT / "docs/paths.json"

Q = 3329
# For comparison, two programs in which both arms hold the same instructions (ctcycles/assembly.py).
EQUAL_ARMS = {"arms.A.0.4": "at the same address modulo 4", "arms.A.0.2": "at another address modulo 4"}


def equal_upper_halves(case):
    """clang compares the upper halves of the lower limb of the sum and of y."""
    x, y = (int.from_bytes(data[:8], "little") for _, data in case.fill)
    return (x + y >> 32 & 0xFFFFFFFF) == y >> 32


# What the secret decides, in words for both paths, and a function that tells which one holds.
SECRETS = {
    "ct_sel_and_or": ("the bit is 0", "the bit is 1", lambda i: i.arguments[0] & 1),
    "ct_table_scan": ("the index is 0", "the index is 15", lambda i: i.arguments[1] == 15),
    "ct_csubq": ("the value is below 3329", "the value is at least 3329",
                 lambda i: 0 <= i.arguments[0] - Q < 1 << 31),
    "ct_frommsg_bits": ("all message bits are 0", "all message bits are 1", lambda i: i.fill[1][1][0] == 255),
    "ct_cmovznz_u64": ("the condition is 0", "the condition is not 0", lambda i: i.arguments[0] != 0),
    "ct_add128": ("the upper halves differ", "the upper halves are equal", equal_upper_halves),
    "ct_ghash_halve": ("the lowest bit is 0", "the lowest bit is 1", lambda i: i.fill[0][1][8] & 1),
    "ct_decompose_wrap": ("the value is at most 43", "the value is above 43",
                          lambda i: 43 < i.arguments[0] < 1 << 31),
    "ct_xts_double": ("the top bit is 0", "the top bit is 1", lambda i: i.fill[0][1][15] >> 7),
    "arms": ("the secret is 0", "the secret is 1", lambda i: i.arguments[0]),
}

SETTINGS = [(target, mode) for target, mode in rule.COSTS]


def secret_of(cell, path):
    zero, one, holds = SECRETS[cell.function.name]
    extreme = pairs.EXTREMES.get(cell.program.function)
    inputs = [i for i in cell.function.inputs if i.name in path.inputs and (not extreme or extreme(i))]
    answers = {bool(holds(i)) for i in inputs}
    if len(answers) != 1:
        raise SystemExit(f"{cell.program.name}: the words for the secret do not tell the paths apart")
    return one if answers.pop() else zero


def times(cell, path, guest_of):
    """When each step begins, from the call on, for every core, mode and memory speed."""
    code, begins = cell.program.code[cell.start], {}
    for target, mode in SETTINGS:
        table = report.measured(cell.program.group, target)
        for wait in measure.WAITS:
            found = fetch.timeline(target, rule.COSTS[target, mode], wait, path, code, guest_of(target))
            total, = table[cell.program.name, cell.start, path.number][mode, wait]
            if found[-1] != total:
                raise SystemExit(f"{cell.program.name} on {target} {mode} {wait}: {found[-1]} and not {total}")
            begins[f"{target} {mode} {wait}"] = found[2:]
    return begins


def path_data(cell, path):
    base = cell.program.code[cell.start].entry
    return {"secret": secret_of(cell, path),
            "steps": [s.instruction.address - base for s in path.steps],
            "on secret": [n for n, s in enumerate(path.steps) if s.secret and s.instruction.kind == "branch"],
            "taken": [n for n, s in enumerate(path.steps) if s.taken]}


def program_data(cells, guest_of):
    """One program at each of its start addresses. Only the times depend on the address."""
    first = cells[0]
    both = [pairs.pair_of(cell) for cell in cells]
    paths = [path_data(first, path) for path in (both[0].jumps, both[0].falls_through)]
    if any(paths != [path_data(cell, path) for path in (pair.jumps, pair.falls_through)] for cell, pair in zip(cells, both)):
        raise SystemExit(f"{first.program.name}: other steps at another address")
    for n, path in enumerate(paths):
        path["begins"] = {cell.start: times(cell, (pair.jumps, pair.falls_through)[n], guest_of)
                          for cell, pair in zip(cells, both)}
    # Settings in which the two secrets shown take the same time and two others do not.
    others = [f"{target} {mode} {wait} {cell.start}" for cell in cells for target, mode in SETTINGS for wait in measure.WAITS
              if report.differs(cell.program.group, target, cell, mode, wait)
              and not report.difference(cell.program.group, target, cell, mode, wait)]
    # The next step shows where a jump leads to, so the text leaves it out.
    entry = first.program.code[first.start].entry
    listed = {step.instruction.address - entry: listing.text(step.instruction, lambda address: "")
              for path in both[0] for step in path.steps}
    return {"name": first.program.name, "function": first.program.function,
            "arms": EQUAL_ARMS.get(first.program.name, ""), "others differ": others,
            "builds": [f"{b.compiler} {b.level}" for b in first.program.builds],
            "code": {f"{a:x}": text for a, text in sorted(listed.items())}, "paths": paths}


def text():
    guests = bench.load_guests()

    def guest_of(target):
        return guests[cores.MODELS[cores.TARGETS[target].model].guest]
    listed = [*zip(report.branching(0), report.branching(2)),
              *((c,) for c in report.cells("arms") if c.program.name in EQUAL_ARMS)]
    rows = [json.dumps(program_data(cells, guest_of), separators=(",", ":")) for cells in listed]
    return "[\n" + ",\n".join(rows) + "\n]\n"


def main():
    new = text()
    if "--check" in sys.argv:
        same = OUTPUT.read_text() == new
        print(f"{OUTPUT.name}: {'identical' if same else 'DIFFERENT'}")
        return not same
    OUTPUT.write_text(new)
    print(f"{OUTPUT.name}: {len(new)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
