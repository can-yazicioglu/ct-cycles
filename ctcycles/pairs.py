"""Which two paths of a program are compared.

Most programs with a secret-dependent branch have two paths. A few have many, one for every index of
a table or every pattern of the top bits of four message bytes. There the paths of the smallest and of
the largest secret are compared: index 0 against index 15, a message of zeros against a message of ones.

The difference is always counted in one direction: the path on which more branches fall through, minus
the other one. If the same number falls through on both, it is the path of the larger secret minus that
of the smaller one. A program for which this does not name two paths is refused.
"""
from typing import NamedTuple

EXTREMES = {
    "ct_table_scan": lambda i: {0: "smallest", 15: "largest"}.get(i.arguments[1]),
    "ct_frommsg_bits": lambda i: {bytes(4): "smallest", b"\xff" * 4: "largest"}.get(i.fill[1][1]),
}


class Pair(NamedTuple):
    falls_through: object  # the path on which more branches are not taken
    jumps: object


def secret_branches(path):
    """The executed branches that depend on a secret, as (address, taken)."""
    return [(s.instruction.address, s.taken) for s in path.steps
            if s.instruction.kind == "branch" and s.secret]


def not_taken(path):
    """How many branches fall through. All of them count, because in the corpus the branches that do not depend on the
    secret go the same way on every path of a code."""
    return sum(s.instruction.kind == "branch" and not s.taken for s in path.steps)


def pair_of(cell):
    """The two paths to compare, or None if the secret does not change the path."""
    paths = cell.paths
    if len(paths) == 1:
        return None
    extreme = EXTREMES.get(cell.program.function)
    if extreme:
        kinds = {extreme(i): i.name for i in cell.function.inputs}
        paths = [cell.path_of(kinds["smallest"]), cell.path_of(kinds["largest"])]
    low, high = sorted(paths, key=not_taken)  # keeps the order of two equal ones
    if low is high or not_taken(low) == not_taken(high) and not extreme:
        raise ValueError(f"{cell.program.name}: no two paths, or the branches do not tell which one comes first")
    return Pair(falls_through=high, jumps=low)
