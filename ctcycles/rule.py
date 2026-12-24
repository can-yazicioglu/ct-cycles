"""The rule: a cycle count from a path and a short list of costs.

Nothing here can see a measured count. The input is a path of the functional model, that is a list
of executed instructions with the direction of every branch, and the costs of the core, which come
from its documentation or from programs of a few lines (docs/rule.md). With memory that answers at
once, every instruction in the list has a fixed cost, with two additions. Where the core fetches
anew, it loses one more cycle if the instruction it goes on with is 32 bits wide and not word
aligned, because that instruction lies in two words. And some instructions have to wait for a
register that was written just before.

The timing mode makes every branch cost the same and fetch anew, one that is not taken at the
instruction right after it. On Ibex a taken one gets a cycle longer, too. The mode also gives every
division its longest time, but this rule refuses divisions.
"""
from typing import NamedTuple


class Costs(NamedTuple):
    load: int
    store: int
    load_use: int   # how much later than the next instruction a loaded value is there
    jump: int
    taken: int
    untaken: int
    untaken_fetches: bool = False  # true with the timing mode on
    store_waits: bool = True  # a store needs its data as early as any other operand
    multiply: int = 1  # the low half of a product
    alu: int = 1
    jump_use: int = 0  # how much earlier than others a jump to a register needs its value
    link: int = 1  # when a jump has written its return address


COSTS = {
    ("ibex-small", "none"): Costs(load=2, store=2, load_use=0, jump=2, taken=3, untaken=1, multiply=3),
    ("ibex-opentitan", "off"): Costs(load=1, store=1, load_use=1, jump=2, taken=2, untaken=1),
    ("ibex-opentitan", "on"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=3, untaken_fetches=True),
    # With PC hardening a jump stays in the decode stage for a second cycle and writes its return
    # address then.
    ("cv32e40s", "off"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=2, jump_use=1, link=2),
    ("cv32e40s", "on"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=3, untaken_fetches=True,
                              jump_use=1, link=2),
    ("cv32e40s-unhardened-pc", "off"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=1, jump_use=1),
    ("cv32e40s-unhardened-pc", "on"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=3,
                                            untaken_fetches=True, jump_use=1),
    ("hazard3-parameters", "none"): Costs(load=1, store=1, load_use=1, jump=2, taken=2, untaken=1, multiply=34,
                                            store_waits=False),
    # The branch predictor of this configuration makes the cost of a branch depend on the past.
    # These are the costs of a branch that the predictor does not know.
    ("hazard3-default", "none"): Costs(load=1, store=1, load_use=1, jump=2, taken=2, untaken=1, store_waits=False),
}


RETURN_ADDRESS = 1  # the register that a call writes


def crosses_a_word(instruction):
    return instruction.size == 4 and instruction.address % 4 == 2


class NoFixedCost(Exception):
    """The time of this instruction depends on its operands or is not in the list."""


def duration(instruction, costs):
    """The cycles of an instruction after which the core does not fetch anew."""
    if instruction.kind in ("mul", "div") and instruction.name != "mul":
        raise NoFixedCost(instruction.name)
    return {"alu": costs.alu, "mul": costs.multiply, "load": costs.load, "store": costs.store,
            "branch": costs.untaken}[instruction.kind]


def cost(step, following, costs):
    """The cycles of an executed instruction that has its operands. `following` is executed next."""
    instruction = step.instruction
    if instruction.kind == "jump":
        cycles = costs.jump
    elif instruction.kind == "branch" and (step.taken or costs.untaken_fetches):
        cycles = costs.taken if step.taken else costs.untaken
    else:
        return duration(instruction, costs)
    # Here the core fetches anew.
    return cycles + (following is not None and crosses_a_word(following))


class Registers:
    """From which cycle on each register can be read, for those that were written."""

    def __init__(self, costs):
        self.costs, self.ready = costs, {}

    def wait(self, instruction, now):
        """How many cycles an instruction waits for its operands when it is its turn."""
        needed = {instruction.rs1, instruction.rs2}
        if instruction.kind == "store" and not self.costs.store_waits:
            needed = {instruction.rs1}
        early = self.costs.jump_use if instruction.name == "jalr" else 0
        return max([0, *(self.ready[r] + early - now for r in needed if r in self.ready)])

    def write(self, instruction, begin):
        """An instruction that begins in this cycle writes its result later."""
        if instruction.kind == "jump":
            self.ready[instruction.rd] = begin + self.costs.link
        elif instruction.rd:
            late = self.costs.load_use if instruction.kind == "load" else 0
            self.ready[instruction.rd] = begin + duration(instruction, self.costs) + late
        self.ready.pop(0, None)  # nothing waits for the register that is always zero


def predict(steps, costs):
    """The cycles between the two marker stores: the first store, the call and the function."""
    registers = Registers(costs)
    now = costs.store
    registers.ready[RETURN_ADDRESS] = now + costs.link
    now += costs.jump + crosses_a_word(steps[0].instruction)
    for step, following in zip(steps, [s.instruction for s in steps[1:]] + [None]):
        begin = now + registers.wait(step.instruction, now)
        registers.write(step.instruction, begin)
        now = begin + cost(step, following, costs)
    return now


def change(steps, off, on):
    """The part of the rule that the mode adds: how much longer a path without a division takes with the mode on. This leaves
    out that a wait right after a branch can disappear when the branch gets longer. docs/rule.md says where."""
    total = 0
    for step, following in zip(steps, [s.instruction for s in steps[1:]] + [None]):
        if step.instruction.kind == "branch":
            total += cost(step, following, on) - cost(step, following, off)
    return total
