"""Which inputs of a program execute the same instructions, and what the timing mode does about it.

The inputs of a function agree in everything that is public. If two of them execute different
sequences of instructions, the sequence depends on a secret.
"""

from dataclasses import replace

import rv32

STACK = 0x00230000  # same as in start/start.S

# Two functions can have many paths, up to one per value of the secret. There the two extreme values
# are compared: the first index of a table with the last one, and a message without any bit set with
# one that has all bits set.
EXTREMES = {
    "ct_table_scan": lambda item, last: item.arguments[1] == (15 if last else 0),
    "ct_frommsg_bits": lambda item, last: item.fill[1][1] == (b"\xff" if last else b"\x00") * 4,
}


def trace_inputs(cell):
    """Interprets a program with each of its inputs and checks the outputs."""
    traces = []
    for item in cell.inputs:
        machine = rv32.Machine(cell.segments)
        for address, data in item.fill:
            machine.write(address, data)
        trace = machine.call(cell.entry, item.arguments, STACK)
        right = all(machine.read(address, len(data)) == data for address, data in item.want)
        if item.result is not None:
            right = right and trace.result == item.result
        if not right:
            raise RuntimeError(f"{cell.program}, start {cell.start}, {item.name}: wrong output")
        trace.buffers = tuple((address, machine.read(address, len(data))) for address, data in item.fill)
        traces.append(trace)
    return traces


def first_inputs(cell, traces):
    """The program with only the first input of every path, and the traces of these inputs."""
    seen = {}
    for position, trace in enumerate(traces):
        seen.setdefault(trace.path, position)
    chosen = list(seen.values())
    return replace(cell, inputs=tuple(cell.inputs[i] for i in chosen)), [traces[i] for i in chosen]


def compared_paths(cell, traces):
    """Returns two paths A and B of a program, whose counts are compared.

    A is the one with more conditional branches that are not taken, or that of the larger secret if both
    have equally many. Returns None if all inputs share one path. Refuses a program for which this does
    not name two paths.
    """
    first_with = {}
    for position, trace in enumerate(traces):
        first_with.setdefault(trace.path, position)
    if len(first_with) == 1:
        return None
    if cell.function in EXTREMES:
        is_extreme = EXTREMES[cell.function]
        a, b = (next(i for i, item in enumerate(cell.inputs) if is_extreme(item, last))
                for last in (False, True))
    elif len(first_with) == 2:
        a, b = first_with.values()
    else:
        raise RuntimeError(f"{cell.program}: {len(first_with)} paths and no rule to pick two")
    if traces[a].path == traces[b].path:
        raise RuntimeError(f"{cell.program}: the two extreme secrets share one path")
    difference = traces[a].branches_not_taken - traces[b].branches_not_taken
    if difference == 0 and cell.function not in EXTREMES:
        raise RuntimeError(f"{cell.program}: the branches do not tell which path comes first")
    # If both extremes have the same number, the larger secret comes first.
    return (traces[a].path, traces[b].path) if difference > 0 else (traces[b].path, traces[a].path)


def check_counts(cell, traces, counts):
    """Inputs with the same path must take the same number of cycles."""
    count_of = {}
    for item, trace, count in zip(cell.inputs, traces, counts, strict=True):
        if count_of.setdefault(trace.path, count) != count:
            raise RuntimeError(f"{cell.program}, start {cell.start}, {item.name}: "
                               "same path, different count")


def effect(off, on):
    """Names what switching the timing mode on does to a difference between two paths."""
    if off == 0:
        return "none" if on == 0 else "exposed"
    if on == 0:
        return "hidden"
    if (off > 0) != (on > 0):
        return "turned"
    if abs(on) == abs(off):
        return "same"
    return "larger" if abs(on) > abs(off) else "smaller"
