#!/usr/bin/env python3
"""Check the proof about two copies of a core once more, in another way.

The claim: two copies of a core get the same instructions and the same answers of the memories, and only values in registers
and loaded data differ. As long as the output `apart` of the pair has never been 1, its output `differ` is never 1. This holds
for runs of any length that begin right after a reset. pair_ibex.sv and pair_cv32e40s.sv say what the two outputs mean.

results/statements/CORE.txt holds statements about the registers of both copies. The solver z3 answers four questions about
them. The inputs may have any value in every cycle.
  start      Right after a reset all statements hold. A register that the reset does not set may have any value.
  step       If all statements hold in a state and `apart` is 0 in this cycle, all statements hold in the next state.
  claim      If all statements hold in a state and `apart` is 0 in this cycle, `differ` is 0.
  not empty  In some state in which all statements hold, there are inputs for which `both_ways` is 1.
The first three together prove the claim by induction. For them the solver looks for a counterexample, so the wanted answer is
`unsatisfiable`. The last one shows that they are not true for want of a state. Its wanted answer is `satisfiable`.

How a design becomes formulas. Yosys only reads the SystemVerilog and turns its processes into cells. None of its passes for
optimisation runs. The class Cycle then says for each kind of cell what it does, bit by bit. A value that the source code
leaves undefined becomes a new variable wherever it is read. So it can be anything, and something else in each copy and in
each cycle.

How the registers are covered. A register has the same name in both copies, and one without a partner is an error. The file was
written for a design that had been simplified before, so it says nothing about three kinds of registers:
  - Some never change after a reset, and some always hold the same as another one. This script finds them and adds a statement
    about each. These statements are proved together with the others, and a wrong one would make an answer wrong.
  - Some have no influence on anything that is asked here, for example those that only lead to the alert outputs. There is no
    statement about them, and they may hold anything. build/formal/second/CORE/no_influence.txt names them.

Usage: python3 formal/cores/second.py [--check] [core ...]      (needs the packages in requirements.txt)
Writes the answers to results/cores_second.json, or compares them with it.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import z3

from circuit import CORES, copies

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
BUILD = ROOT / "build/formal/second"
STATEMENTS = ROOT / "results/statements"
OUTPUT = ROOT / "results/cores_second.json"
YOSYS = (sys.executable, "-c", "import sys, yowasp_yosys as yosys; sys.exit(yosys.run_yosys(sys.argv[1:]))")

# The kinds of statements, as the files name them.
ALWAYS_0 = "in each copy, always 0"
ALWAYS_1 = "in each copy, always 1"
ONE_OF = "in each copy, at least one of these"
OUTPUTS = "outputs of the pair that are always 1"
MAY_DIFFER = "may differ between the copies, all other registers with influence are equal"

WANTED = {"start": "unsatisfiable", "step": "unsatisfiable", "claim": "unsatisfiable", "not empty": "satisfiable"}


def translate(name, core):
    """The netlist of a pair, as Yosys reads it from the source code."""
    folder, tree = BUILD / name, (ROOT / "third_party" / core.source).resolve()
    if not tree.exists():
        raise SystemExit(f"The source code of {core.source} is missing. Run: make cores")
    folder.mkdir(parents=True, exist_ok=True)
    folder = folder.resolve()  # Yosys runs in a sandbox that does not follow links
    netlist, script = folder / "pair.json", folder / "pair.ys"
    read = ["read_slang --no-proc --no-implicit-memories --threads 1 --std latest --libext .sv --top pair", *core.defines,
            *(f"-y {tree / path}" for path in core.libraries), *(f"-I {tree / path}" for path in core.includes),
            *copies(core, tree, folder), *(tree / path for path in core.files), *(ROOT / path for path in core.own),
            HERE / core.pair]
    # Without -noopt, Yosys would already decide about some undefined values here.
    script.write_text(" ".join(map(str, read)) + f"\nproc -norom -noopt\nwrite_json {netlist}\n")
    done = subprocess.run([*YOSYS, "-s", script], capture_output=True, text=True)
    (folder / "pair.log").write_text(done.stdout + done.stderr)
    if done.returncode:
        raise SystemExit((done.stdout + done.stderr)[-3000:])
    modules = json.loads(netlist.read_text())["modules"]
    if list(modules) != ["pair"]:
        raise SystemExit(f"{name}: one flat module is expected, not {', '.join(modules)}")
    return modules["pair"]


# A formula is True, False or a term of z3. These functions fold constants, so that a part of a core that is switched off in
# its configuration leaves no trace.

def joined(bits, neutral, join):
    left = []
    for bit in bits:
        if bit is (not neutral):
            return bit
        if bit is not neutral:
            left.append(bit)
    return join(left) if len(left) > 1 else left[0] if left else neutral


def all_of(bits):
    return joined(bits, True, z3.And)


def any_of(bits):
    return joined(bits, False, z3.Or)


def opposite(a):
    if isinstance(a, bool):
        return not a
    return a.arg(0) if z3.is_not(a) else z3.Not(a)


def unequal(a, b):
    if isinstance(a, bool):
        return opposite(b) if a else b
    if isinstance(b, bool):
        return opposite(a) if b else a
    return False if a.eq(b) else z3.Xor(a, b)


def choose(select, one, zero):
    """`one` where `select` is true, else `zero`."""
    if isinstance(select, bool):
        return one if select else zero
    if isinstance(one, bool):
        return any_of([select, zero]) if one else all_of([opposite(select), zero])
    if isinstance(zero, bool):
        return any_of([opposite(select), one]) if zero else all_of([select, one])
    return one if one.eq(zero) else z3.If(select, one, zero)


# A number is a list of formulas, the lowest bit first.

def differs(a, b):
    return any_of([unequal(x, y) for x, y in zip(a, b, strict=True)])


def odd(a):
    """Is the number of ones odd?"""
    out = False
    for x in a:
        out = unequal(out, x)
    return out


def less(a, b):
    """The highest bit in which two numbers differ decides."""
    out = False
    for x, y in zip(a, b, strict=True):
        out = choose(unequal(x, y), y, out)
    return out


def total(a, b, carry=False):
    out = []
    for x, y in zip(a, b, strict=True):
        half = unequal(x, y)
        out.append(unequal(half, carry))
        carry = choose(half, carry, x)
    return out


def difference(a, b):
    return total(a, [opposite(y) for y in b], True)


def product(a, b):
    out = [False] * len(a)
    for place, y in enumerate(b):
        out[place:] = total(out[place:], [all_of([x, y]) for x in a[:len(a) - place]])
    return out


def moved_down(a, places, fill=False):
    """A shift to the right by a number of places."""
    for n, select in enumerate(places):
        a = [choose(select, a[i + 2 ** n] if i + 2 ** n < len(a) else fill, x) for i, x in enumerate(a)]
    return a


def moved_up(a, places):
    return moved_down(a[::-1], places)[::-1]


# What most of the cells do. Those of the first group work on each bit alone, those of the second one have one bit as their
# result, and those of the third one work on numbers that are as wide as their result. Cycle.output has the other cells.
BITWISE = {
    "$not": opposite,
    "$and": lambda x, y: all_of([x, y]),
    "$or": lambda x, y: any_of([x, y]),
    "$xor": unequal,
}
ONE_BIT = {
    "$reduce_and": all_of,
    "$reduce_or": any_of,
    "$reduce_xor": odd,
    "$reduce_xnor": lambda a: opposite(odd(a)),
    "$logic_not": lambda a: opposite(any_of(a)),
    "$logic_and": lambda a, b: all_of([any_of(a), any_of(b)]),
    "$logic_or": lambda a, b: any_of(a + b),
    "$eq": lambda a, b: opposite(differs(a, b)),
    "$ne": differs,
    "$lt": less,
    "$le": lambda a, b: opposite(less(b, a)),
    "$gt": lambda a, b: less(b, a),
    "$ge": lambda a, b: opposite(less(a, b)),
}
NUMBER = {
    "$add": total,
    "$sub": difference,
    "$neg": lambda a: difference([False] * len(a), a),
    "$mul": product,
}
SHIFTS = ("$shl", "$shr", "$sshr")


def signed(cell):
    """Does an operand go on with its sign above its own width? It does if all have one. A shift only asks the first one."""
    names = "A" if cell["type"] in SHIFTS else "AB"
    return all(int(cell["parameters"].get(f"{name}_SIGNED", "1"), 2) for name in names)


class Circuit:
    """The netlist of a pair. A wire carries one bit and has a number. A register has the number of the wire that it drives."""

    def __init__(self, module):
        self.wires = {name: net["bits"] for name, net in module["netnames"].items() if not net["hide_name"]}
        self.inputs = {wire: f"{name}[{place}]" for name, port in module["ports"].items() if port["direction"] == "input"
                       for place, wire in enumerate(port["bits"])}
        self.driver = {}  # wire: the cell that drives it, and the place in the output of this cell
        self.source = {}  # register: the wire from which it takes its next value
        self.reset = {}   # register: its value after a reset, "0", "1", or something else if it is not known
        for cell in module["cells"].values():
            self.add(cell)
        for cell in module["cells"].values():
            if "Q" in cell["connections"]:
                self.check_clock(cell)
        self.name = {}
        for name, wires in self.wires.items():
            for place, wire in enumerate(wires):
                self.name.setdefault(wire, f"{name}[{place}]" if len(wires) > 1 else name)
        self.partner = self.partners()

    def add(self, cell):
        port = cell["connections"]
        is_register = cell["type"] in ("$aldff", "$dff")  # with a reset, and without
        out = port["Q" if is_register else "Y"]
        if any(wire in self.driver or wire in self.source for wire in out):
            raise SystemExit("two cells drive the same wire")
        if is_register:
            self.source.update(zip(out, port["D"], strict=True))
            self.reset.update(zip(out, port.get("AD", "x" * len(out)), strict=True))
        else:
            self.driver.update((wire, (cell, place)) for place, wire in enumerate(out))

    def check_clock(self, cell):
        """All registers follow the rising edge of the one clock, and the one reset if they have one."""
        for port, name, level in ("CLK", "clk", 1), ("ALOAD", "rst_n", 0):
            if port in cell["connections"]:
                wire = self.origin(cell["connections"][port][0])
                if wire != self.wires[name][0] or int(cell["parameters"][f"{port}_POLARITY"], 2) != level:
                    raise SystemExit(f"a register does not follow {name}")

    def origin(self, wire):
        """The other end of a mere connection."""
        while wire in self.driver and self.driver[wire][0]["type"] == "$buf":
            cell, place = self.driver[wire]
            wire = cell["connections"]["A"][place]
        return wire

    def partners(self):
        """For each register in a copy the register with the same name in the other copy."""
        if not self.source.keys() <= self.name.keys():
            raise SystemExit("a register has no name")
        named = [{(name.removeprefix(f"copy[{n}]."), place): wire for name, wires in self.wires.items()
                  if name.startswith(f"copy[{n}].") for place, wire in enumerate(wires) if wire in self.source}
                 for n in (0, 1)]
        if alone := named[0].keys() ^ named[1].keys():
            raise SystemExit(f"only one copy has the register {min(alone)[0]}")
        pairs = {(one, named[1][name]) for name, one in named[0].items()}
        out = dict(pairs) | {other: one for one, other in pairs}
        if len(out) != 2 * len(pairs):
            raise SystemExit("two names stand for one register in one copy and for two in the other")
        return out


class Table(dict):
    """A dictionary that works out an entry when it is looked up for the first time."""

    def __init__(self, work):
        super().__init__()
        self.work = work

    def __missing__(self, key):
        self[key] = out = self.work(key)
        return out


class Cycle:
    """One clock cycle without a reset: what the wires carry, as formulas over the registers and the inputs.

    Only what is asked for is worked out. A side of a selection that is never chosen is not looked at."""

    def __init__(self, circuit, registers, label):
        self.circuit, self.registers = circuit, registers
        self.known = {wire: z3.Bool(f"{label} {name}") for wire, name in circuit.inputs.items()}
        self.known |= {"0": False, "1": True, circuit.wires["rst_n"][0]: True}
        self.numbers = Table(self.number)
        self.several = Table(self.more_than_one)

    def bit(self, wire):
        if wire in self.circuit.source:
            return self.registers[wire]
        if wire not in self.known:
            if wire not in self.circuit.driver:  # the constant x, or a wire that nothing drives
                return z3.FreshBool("undefined")
            self.known[wire] = None
            self.known[wire] = self.output(*self.circuit.driver[wire])
        if self.known[wire] is None:
            raise SystemExit(f"a loop of wires without a register: {self.circuit.name.get(wire)}")
        return self.known[wire]

    def bits(self, wires):
        return [self.bit(wire) for wire in wires]

    def output(self, cell, place):
        """What a cell puts on one of its output wires."""
        kind, port = cell["type"], cell["connections"]
        if kind in BITWISE:
            return BITWISE[kind](*[operand[0] for operand in self.operands(cell, [place])])
        if kind in ONE_BIT:
            return place == 0 and self.decision(cell)
        if kind in NUMBER or kind in SHIFTS:
            return self.numbers[port["Y"][0]][place]
        match kind:
            case "$buf":
                return self.bit(port["A"][place])
            case "$mux":
                return self.either(port["S"][0], port["B"][place], port["A"][place])
            case "$bwmux":
                return self.either(port["S"][place], port["B"][place], port["A"][place])
            case "$bmux":
                return self.entry(port["A"][place::len(port["Y"])], port["S"])
            case "$pmux":
                return self.one_of_many(port, place)
            case "$demux":
                number, place = divmod(place, len(port["A"]))
                chosen = [bit if number >> n & 1 else opposite(bit) for n, bit in enumerate(self.bits(port["S"]))]
                return all_of([self.bit(port["A"][place]), *chosen])
        raise SystemExit(f"this script does not know what a cell {kind} does")

    def operands(self, cell, places):
        """These places of the one or two operands of a cell."""
        words = [cell["connections"][name] for name in ("A", "B") if name in cell["connections"]]
        return [[self.bit(word[place]) if place < len(word) else signed(cell) and self.bit(word[-1]) for place in places]
                for word in words]

    def decision(self, cell):
        """A result of one bit."""
        kind, port = cell["type"], cell["connections"]
        operands = self.operands(cell, range(max(len(port["A"]), len(port.get("B", ())))))
        if kind in ("$lt", "$le", "$gt", "$ge") and signed(cell):
            for operand in operands:  # a number with a minus sign is less than one without
                operand[-1] = opposite(operand[-1])
        return ONE_BIT[kind](*operands)

    def number(self, wire):
        """The result of the cell whose lowest output wire this is."""
        cell, _ = self.circuit.driver[wire]
        kind, port = cell["type"], cell["connections"]
        width = len(port["Y"])
        if kind in NUMBER:
            return NUMBER[kind](*self.operands(cell, range(width)))
        a, _ = self.operands(cell, range(max(width, len(port["A"]))))
        places = self.bits(port["B"])
        if kind == "$shl":
            return moved_up(a, places)[:width]
        return moved_down(a, places, kind == "$sshr" and signed(cell) and a[-1])[:width]

    def either(self, select, one, zero):
        """The wire `one` where the wire `select` carries 1, else the wire `zero`."""
        select = self.bit(select)
        if isinstance(select, bool):
            return self.bit(one if select else zero)
        return choose(select, self.bit(one), self.bit(zero))

    def entry(self, wires, number):
        """The wire at this place of a list. The netlist fills up a list that is too short for some numbers with x."""
        if not number:
            return self.bit(wires[0])
        half, highest = len(wires) // 2, self.bit(number[-1])
        if isinstance(highest, bool):
            return self.entry(wires[half:] if highest else wires[:half], number[:-1])
        return choose(highest, self.entry(wires[half:], number[:-1]), self.entry(wires[:half], number[:-1]))

    def one_of_many(self, port, place):
        """Many inputs, each with a select of its own. The source code does not say what comes out if several are set."""
        out, width = self.bit(port["A"][place]), len(port["Y"])
        for n, select in enumerate(self.bits(port["S"])):
            if select is not False:
                out = choose(select, self.bit(port["B"][n * width + place]), out)
        return choose(self.several[tuple(port["S"])], z3.FreshBool("undefined"), out)

    def more_than_one(self, wires):
        bits = self.bits(wires)
        return any_of([all_of([a, b]) for n, a in enumerate(bits) for b in bits[:n]])


class Statements:
    """The statements about a pair: those of the file, and those that it leaves out."""

    def __init__(self, circuit, text):
        self.circuit = circuit
        self.lines = {kind: [] for kind in (ALWAYS_0, ALWAYS_1, ONE_OF, OUTPUTS, MAY_DIFFER)}
        for line in text.splitlines():
            if line.startswith("# "):
                lines = self.lines[line.removeprefix("# ")]
            elif line:
                lines.append(line)
        named = {kind: {circuit.origin(wire) for wire in self.wires_of(kind)} & circuit.source.keys() for kind in self.lines}
        self.constant = dict.fromkeys(named[ALWAYS_0], False) | dict.fromkeys(named[ALWAYS_1], True)
        self.free = self.both(named[MAY_DIFFER])
        self.windows = [wire for wire in self.wires_of(MAY_DIFFER) if circuit.origin(wire) not in circuit.source]  # see shown()
        # At first every register that the file does not name is taken to keep its value from the reset.
        self.kept = {register: value == "1" for register, value in circuit.reset.items()
                     if value in ("0", "1") and not any(register in registers for registers in named.values())}
        self.twins = {}
        self.complete()

    def wires(self, name, copy):
        """The wires that a name of the file stands for in one copy, for example `fifo_q[4:3,1]`."""
        name, places = re.fullmatch(r"(.+?)(?:\[([\d:,]+)\])?", name).groups()
        wires = self.circuit.wires.get(f"copy[{copy}].core.{name}") or self.circuit.wires.get(name)
        if wires is None:
            raise SystemExit(f"there is no register {name}")
        if places is None:
            return wires
        ends = [[int(end) for end in part.split(":")] for part in places.split(",")]
        return [wires[place] for part in ends for place in range(part[-1], part[0] + 1)]

    def wires_of(self, kind):
        """All wires that the statements of one kind name."""
        return [wire for line in self.lines[kind] for term in line.split(" or ") for copy in (0, 1)
                for wire in self.wires(term.removeprefix("not "), copy)]

    def about(self, cycle):
        """Every statement as a text and as a formula about the state in which a cycle begins."""
        for kind in ALWAYS_0, ALWAYS_1:
            for name in self.lines[kind]:
                for copy in 0, 1:
                    bits = cycle.bits(self.wires(name, copy))
                    yield f"copy {copy}: {name} is {kind[-8:]}", all_of(bits) if kind == ALWAYS_1 else opposite(any_of(bits))
        for line in self.lines[ONE_OF]:
            for copy in 0, 1:
                yield f"copy {copy}: {line}", any_of([self.term(cycle, term, copy) for term in line.split(" or ")])
        for name in self.lines[OUTPUTS]:
            yield f"{name} is 1", all_of(cycle.bits(self.wires(name, 0)))
        for register, value in self.kept.items():
            if register in self.covered:
                yield f"{self.circuit.name[register]} keeps its value", opposite(unequal(cycle.registers[register], value))
        for one, other in self.equal() + list(self.twins.items()):
            yield (f"{self.circuit.name[one]} equals {self.circuit.name[other]}",
                   opposite(unequal(cycle.registers[one], cycle.registers[other])))

    def term(self, cycle, term, copy):
        wire, = self.wires(term.removeprefix("not "), copy)
        return opposite(cycle.bit(wire)) if term.startswith("not ") else cycle.bit(wire)

    def equal(self):
        """The pairs of registers that hold the same in both copies, apart from those that never change."""
        special = self.free | self.constant.keys() | self.kept.keys()
        return [(one, other) for one, other in self.circuit.partner.items()
                if one < other and one in self.covered and one not in special]

    def value(self, register):
        """A register in a state in which the statements hold. If they say that it never changes, it gets its value, and if they
        say that it is equal in both copies, both get the same variable. This makes the questions small."""
        for values in self.constant, self.kept:
            if register in values:
                return values[register]
        if register not in self.free:
            register = min(register, self.circuit.partner.get(register, register))
        return z3.Bool(self.circuit.name[register])

    def complete(self):
        """Find what the file leaves out. Each round takes back what turned out to be too much in the last one."""
        while True:
            self.explore()
            changing, shown = self.changing(), self.shown()
            if not changing and shown <= self.free:
                break
            for register in changing:
                del self.kept[register]
            self.free |= self.both(shown)
        self.find_twins()

    def both(self, registers):
        """These registers and those of the other copy. A register that may differ from its partner has none that equals it."""
        return registers | {self.circuit.partner[register] for register in registers if register in self.circuit.partner}

    def explore(self):
        """Work out what the questions need, and which registers that takes."""
        circuit = self.circuit
        self.now = Cycle(circuit, Table(self.value), "now")
        self.then = Cycle(circuit, Table(lambda register: self.now.bit(circuit.source[register])), "then")
        self.now.bits(circuit.wires[output][0] for output in ("apart", "differ", "both_ways"))
        self.now.bits(self.windows)
        for kind in ALWAYS_0, ALWAYS_1, ONE_OF, OUTPUTS:
            self.now.bits(self.wires_of(kind))
            self.then.bits(self.wires_of(kind))
        self.covered = set()
        while more := self.now.registers.keys() - self.covered:
            self.covered |= more
            self.now.bits(circuit.partner.get(register, register) for register in more)
            self.then.bits(more - self.free)

    def changing(self):
        """The registers that do not keep their value from the reset."""
        moves = [(register, unequal(self.then.bit(register), value)) for register, value in self.kept.items()
                 if register in self.covered]
        _, possible = ask([], moves)
        return possible

    def shown(self):
        """The registers behind some names in the list of those that may differ. These names belong to wires that show a
        register through a selection that never changes."""
        registers = {value.get_id(): register for register, value in self.now.registers.items() if not isinstance(value, bool)}
        out = set()
        for wire in self.windows:
            value = self.now.bit(wire)
            if not isinstance(value, bool):  # in the first rounds the register still seems to be constant
                if value.get_id() not in registers:
                    raise SystemExit(f"this is neither a register nor a wire that shows one: {self.circuit.name[wire]}")
                out |= {registers[value.get_id()], self.circuit.partner[registers[value.get_id()]]}
        return out

    def find_twins(self):
        """Find the registers that begin with the same value as another one and always take the same value at the same time."""
        first = {}
        for register in sorted(self.covered - self.free - self.constant.keys() - self.kept.keys()):
            before, after = self.now.bit(register), self.then.bit(register)
            if register <= self.circuit.partner.get(register, register) and not isinstance(after, bool):
                parts = [after]
                if z3.is_app_of(after, z3.Z3_OP_ITE) and after.arg(2).eq(before):  # it takes a value or keeps its own
                    parts = [after.arg(0), after.arg(1)]
                key = self.circuit.reset[register], *(part.get_id() for part in parts)
                if first.setdefault(key, register) != register:
                    self.twins[register] = first[key]


def split(formula):
    """Parts of a formula, of which at least one is true exactly if the formula is."""
    if z3.is_or(formula):
        return [part for child in formula.children() for part in split(child)]
    if z3.is_and(formula):
        children = formula.children()
        for n, child in enumerate(children):
            if z3.is_or(child):
                return [z3.And(*children[:n], part, *children[n + 1:]) for part in split(child)]
    return [formula]


def ask(facts, doubts):
    """Can a doubt be true while all facts are? One doubt is asked after the other, because that is easier to answer.
    A doubt is a pair of a name and a formula. Returns the answer and the names that it is about."""
    solver = z3.SolverFor("QF_FD")
    solver.add(*facts)
    flags = [z3.Bool(f"doubt {n}") for n in range(len(doubts))]
    for flag, (_, doubt) in zip(flags, doubts):
        solver.add(z3.Implies(flag, doubt))
    answers = [solver.check(flag) if doubt is not False else z3.unsat for flag, (_, doubt) in zip(flags, doubts)]
    for answer, text in (z3.sat, "satisfiable"), (z3.unknown, "unknown"):
        if answer in answers:
            return text, list(dict.fromkeys(name for given, (name, _) in zip(answers, doubts) if given == answer))
    return "unsatisfiable", []


def questions(circuit, statements):
    """The four questions about a pair: what is given, and what has to be impossible, or possible in the last one."""
    now, then = statements.now, statements.then
    values = {"0": False, "1": True}
    first = Cycle(circuit, Table(lambda register: values.get(circuit.reset[register], z3.FreshBool("undefined"))), "first")
    apart, differ, both_ways = now.bits(circuit.wires[output][0] for output in ("apart", "differ", "both_ways"))
    facts = [formula for _, formula in statements.about(now)]
    return {
        "start": ([], [(text, opposite(formula)) for text, formula in statements.about(first)]),
        "step": ([*facts, opposite(apart)], [(text, opposite(formula)) for text, formula in statements.about(then)]),
        "claim": ([*facts, opposite(apart)], [("differ is 1", part) for part in split(differ)]),
        "not empty": (facts, [("both_ways is 1", both_ways)]),
    }


def check(name, core):
    """Ask the four questions about a pair and return the answers."""
    circuit = Circuit(translate(name, core))
    statements = Statements(circuit, (STATEMENTS / f"{name}.txt").read_text())
    asked = questions(circuit, statements)
    if statements.now.registers.keys() != statements.covered:
        raise SystemExit("a register is used that no statement is about")
    idle = sorted(circuit.name[register] for register in circuit.source.keys() - statements.covered)
    (BUILD / name / "no_influence.txt").write_text("".join(f"{register}\n" for register in idle))
    found = len(statements.kept.keys() & statements.covered) + len(statements.twins)
    print(f"{name}: {len(circuit.source)} register bits, {len(idle)} of them without influence, "
          f"{found} statements found in addition", flush=True)
    answers = {}
    for question, (facts, doubts) in asked.items():
        begin = time.monotonic()
        answers[question], names = ask(facts, doubts)
        print(f"  {question:10} {answers[question]:14} {time.monotonic() - begin:6.1f} s", flush=True)
        if answers[question] != WANTED[question]:
            print("".join(f"    {text}\n" for text in names[:10]), end="")
    return answers


def main():
    parser = argparse.ArgumentParser(description="Check the proof about two copies of a core in a second way.")
    parser.add_argument("--check", action="store_true", help="compare the answers with results/cores_second.json")
    parser.add_argument("cores", nargs="*", metavar="core", help=f"one of {', '.join(CORES)} (without a name: all of them)")
    options = parser.parse_args()
    if unknown := set(options.cores) - CORES.keys():
        parser.error(f"unknown core: {', '.join(unknown)}")
    sys.setrecursionlimit(1_000_000)  # a formula follows the wires back to the registers, one step after the other
    answers = {name: check(name, CORES[name]) for name in options.cores or CORES}
    stored = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
    if options.check:
        if any(stored.get(name) != given for name, given in answers.items()):
            raise SystemExit(f"{OUTPUT.name} differs from the new answers")
        print(f"{OUTPUT.name}: identical")
    else:
        stored |= answers
        OUTPUT.write_text(json.dumps({name: stored[name] for name in CORES if name in stored}, indent=1) + "\n")
    if any(given != WANTED for given in answers.values()):
        raise SystemExit("an answer is not the wanted one")


if __name__ == "__main__":
    main()
