"""Run programs in the functional model and compare what they compute with the expected outputs."""
from typing import NamedTuple

from .isa import Machine


RETURN_ADDRESS = 0x0010_0FF0  # any word outside the function


class Run(NamedTuple):
    input: object
    steps: tuple    # of isa.Step
    result: int     # a0 at the end
    buffers: tuple  # the filled buffers at the end, as (address, bytes)

    @property
    def path(self):
        """What identifies a path: the executed addresses, and for every branch its direction, which
        the addresses do not show when a branch leads to the next instruction. The lowest bit of an
        address is always zero, so it holds the direction."""
        return tuple(s.instruction.address | s.taken for s in self.steps)


class WrongOutput(Exception):
    pass


def run(code, function, case):
    machine = Machine(code.segments + case.fill)
    for position in function.secret_arguments:
        machine.secret_registers[10 + position] = True
    for position in function.secret_buffers:
        address, data = case.fill[position]
        machine.secret_bytes.update(range(address, address + len(data)))
    steps = machine.call(code.entry, case.arguments, RETURN_ADDRESS)
    if case.result is not None and machine.registers[10] != case.result:
        raise WrongOutput(f"{case.name}: result {machine.registers[10]:x}, expected {case.result:x}")
    for address, data in case.want:
        if machine.read_bytes(address, len(data)) != data:
            raise WrongOutput(f"{case.name}: buffer at {address:x}")
    buffers = tuple((address, machine.read_bytes(address, len(data))) for address, data in case.fill)
    return Run(case, tuple(steps), machine.registers[10], buffers)


def run_all(code, function):
    return [run(code, function, case) for case in function.inputs]


def branch_directions(runs):
    """For every conditional branch that was executed: the set of directions it went."""
    out = {}
    for r in runs:
        for s in r.steps:
            if s.instruction.kind == "branch":
                out.setdefault(s.instruction.address, set()).add(s.taken)
    return out
