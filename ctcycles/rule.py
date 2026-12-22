"""The rule: a cycle count from an instruction trace and a short list of costs.

Nothing here can see a measured count. The input is a path of the functional model, that is a list
of executed instructions, and the costs of the core, which come from its documentation and are
checked on programs of a few lines (docs/costs.md). With memory that answers at once, every
instruction has a fixed cost, with one addition. Where the core fetches anew, it loses one more
cycle if the instruction it goes on with is 32 bits wide and not word aligned, because that
instruction lies in two words.

The timing mode changes two things. A branch that is not taken costs as much as a taken one, and it
fetches anew too, at the instruction right after it.
"""
from typing import NamedTuple


class Costs(NamedTuple):
    load: int
    store: int
    load_use: int   # added when the next instruction needs the loaded value
    jump: int
    taken: int
    untaken: int
    untaken_fetches: bool = False  # true with the timing mode on
    store_waits: bool = True  # a store needs its data as early as any other operand
    multiply: int = 1  # the low half of a product
    alu: int = 1


COSTS = {
    ("ibex-small", "none"): Costs(load=2, store=2, load_use=0, jump=2, taken=3, untaken=1, multiply=3),
    ("ibex-opentitan", "off"): Costs(load=1, store=1, load_use=1, jump=2, taken=2, untaken=1),
    ("ibex-opentitan", "on"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=3, untaken_fetches=True),
    ("cv32e40s", "off"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=2),
    ("cv32e40s", "on"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=3, untaken_fetches=True),
    ("cv32e40s-unhardened-pc", "off"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=1),
    ("cv32e40s-unhardened-pc", "on"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=3,
                                            untaken_fetches=True),
    ("hazard3-parameters", "none"): Costs(load=1, store=1, load_use=1, jump=2, taken=2, untaken=1, multiply=34,
                                            store_waits=False),
    # The branch predictor of this configuration makes the cost of a branch depend on the past.
    # These are the costs of a branch that the predictor does not know.
    ("hazard3-default", "none"): Costs(load=1, store=1, load_use=1, jump=2, taken=2, untaken=1, store_waits=False),
}


def crosses_a_word(instruction):
    return instruction.size == 4 and instruction.address % 4 == 2


class NoFixedCost(Exception):
    """The time of this instruction depends on its operands or is not in the list."""


def cost(step, following, costs):
    """The cycles of one executed instruction. `following` is the instruction executed next."""
    instruction, kind = step.instruction, step.instruction.kind
    if kind == "branch":
        fetches = step.taken or costs.untaken_fetches
        cycles = costs.taken if step.taken else costs.untaken
    elif kind == "jump":
        fetches, cycles = True, costs.jump
    elif kind == "load":
        needs = (following.rs1, following.rs2) if following else ()
        if following and following.kind == "store" and not costs.store_waits:
            needs = (following.rs1,)
        used = instruction.rd and instruction.rd in needs
        fetches, cycles = False, costs.load + (costs.load_use if used else 0)
    elif kind == "store":
        fetches, cycles = False, costs.store
    elif kind == "alu":
        fetches, cycles = False, costs.alu
    elif instruction.name == "mul":
        fetches, cycles = False, costs.multiply
    else:
        raise NoFixedCost(instruction.name)
    return cycles + (fetches and following is not None and crosses_a_word(following))


def predict(steps, costs):
    """The cycles between the two marker stores: the first store, the call and the function."""
    cycles = costs.store + costs.jump + crosses_a_word(steps[0].instruction)
    for step, following in zip(steps, [s.instruction for s in steps[1:]] + [None]):
        cycles += cost(step, following, costs)
    return cycles


def change(steps, off, on):
    """The part of the rule that the mode adds: how much longer a path takes with the mode on."""
    total = 0
    for step, following in zip(steps, [s.instruction for s in steps[1:]] + [None]):
        if step.instruction.kind == "branch":
            total += cost(step, following, on) - cost(step, following, off)
    return total
