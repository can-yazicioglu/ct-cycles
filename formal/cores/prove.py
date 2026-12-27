#!/usr/bin/env python3
"""Prove that with the timing mode on, a core asks its memories for the same in the same cycles, whatever its registers hold.

Two copies of a core run side by side. They get the same instructions and the same answers of the memories, and only the values
in their registers and the loaded data differ (pair_ibex.sv, pair_cv32e40s.sv). The claim holds as long as both go on at the
same instruction addresses, access the same data addresses, and execute nothing that the claim leaves out (circuit.py). So it
does not matter which way a branch goes, if both ways lead to the same place.

The proof is an induction over the cycles, for runs of any length. It needs statements that hold in every state:
  1. about one copy: a register never leaves its first value, or two or three control bits never have certain values together,
  2. about both copies: a register is equal in both, or an output of the pair named in WIRES is 1.
Random runs suggest the statements of the first kind. Of the second kind all are tried. Those that do not hold at the start are
dropped. Then a solver looks for a cycle in which all of them hold before and one does not hold afterwards. That one is dropped,
until no such cycle is left. With what remains, the solver shows that the copies never ask for different things. It also shows
that a branch can still go both ways, and on CV32E40S that two divisions can be in different steps. Otherwise the claim would say
nothing about them.

Writes results/cores.json and the statements to results/statements/. Usage: python3 formal/cores/prove.py [--check] [core ...]
"""
import argparse
import itertools
import json
import re
import subprocess
from collections import defaultdict

import numpy
from pysat.solvers import Solver

import circuit

RESULTS = circuit.ROOT / "results"
INSIDE = "copy[0].core."
CONTROL, COUNTER = 8, 3  # statements about two bits look at registers of up to 8 bits, those about three at registers of up to 3
SAME, OTHER = 6000, 20000  # cycles of the random runs, 512 at a time
WIRES = ("on_course", "in_step", "same_ways")  # outputs of a pair that are tried as a statement about both copies


class Circuit:
    """Gates, and registers and outputs with their names, from a file in the format AIGER. A literal is twice the number of a
    signal, plus 1 for its opposite. The signals are 0, the inputs, the registers and the gates, in this order."""

    def __init__(self, path):
        data = path.read_bytes()
        _, _, self.inputs, self.registers, outputs, gates = data[:data.index(b"\n")].split()
        self.inputs, self.registers, outputs, gates = map(int, (self.inputs, self.registers, outputs, gates))
        lines = data.split(b"\n", 1 + self.registers + outputs)
        rows = [[int(n) for n in line.split()] for line in lines[1:1 + self.registers]]
        self.next = [row[0] for row in rows]
        self.start = [row[1] if len(row) > 1 else 0 for row in rows]  # 0, 1, or the register itself: any value
        self.first_gate = 1 + self.inputs + self.registers
        self.gates, rest = self.read_gates(lines[-1], gates)
        names = {(kind, int(n)): name for kind, n, name in re.findall(r"^([lo])(\d+) (.*)$", rest.decode(), re.MULTILINE)}
        self.output = {names["o", n]: int(lines[1 + self.registers + n]) for n in range(outputs)}
        self.names = [names["l", n].split() for n in range(self.registers)]

    def read_gates(self, data, count):
        position, gates = 0, []

        def number():
            nonlocal position
            value = shift = 0
            while True:
                byte = data[position]
                position += 1
                value |= (byte & 127) << shift
                shift += 7
                if byte < 128:
                    return value

        for n in range(count):
            left = 2 * (self.first_gate + n) - number()
            gates.append((left, left - number()))
        return gates, data[position:]

    def literal(self, register):
        return 2 * (1 + self.inputs + register)

    def register(self, literal):
        return (literal >> 1) - 1 - self.inputs


class Pair(Circuit):
    """The circuit of two copies. Every register of the second copy has a partner in the first one."""

    def __init__(self, path):
        super().__init__(path)
        number = {name: n for n, names in enumerate(self.names) for name in names}
        self.partner = {}
        for n, names in enumerate(self.names):
            in_second = [name for name in names if name.startswith("copy[1].")]
            partners = {number[name.replace("copy[1]", "copy[0]", 1)] for name in in_second}
            if len(partners) > 1:
                raise SystemExit(f"these are different registers in the first copy: {in_second}")
            for partner in partners or ([] if any(name.startswith("copy") for name in names) else [n]):
                self.partner[partner] = n  # a register of both copies, or of none, is its own partner
        self.first = sorted(self.partner)
        if len(set(self.first) | set(self.partner.values())) != self.registers:
            raise SystemExit("a register belongs to no copy, or to one only")

    def name(self, register):
        """The shortest name of a register, inside of the first copy if it is there, and none of the ports that were added."""
        inside = [name.removeprefix(INSIDE) for name in self.names[register] if name.startswith(INSIDE)]
        own = [name for name in inside if not name.startswith("s_")]
        return min(own or inside or self.names[register], key=lambda name: (len(name), name))

    def in_second_copy(self, clause):
        return tuple(self.literal(self.partner[self.register(literal)]) ^ (literal & 1) for literal in clause)


class Question:
    """A solver that knows the circuit in one cycle and in the next. Gates become clauses when a question needs them."""

    def __init__(self, pair):
        self.pair, self.solver, self.last = pair, Solver(name="cadical153"), 1
        self.solver.add_clause([-1])  # variable 1 stands for signal 0, which is false
        self.words = [{0: 1}, {0: 1}]  # signal to variable, for this cycle and for the next one
        self.first = [self.word(pair.literal(n) ^ 1 ^ value) for n, value in enumerate(pair.start) if value in (0, 1)]

    def new(self):
        self.last += 1
        return self.last

    def word(self, literal, later=0):
        """The solver's word for a literal, in this cycle or in the next one, after its gates have been added."""
        pair, words = self.pair, self.words[later]
        missing, waiting = set(), [literal >> 1]
        while waiting:
            signal = waiting.pop()
            if signal not in words and signal not in missing:
                missing.add(signal)
                if signal >= pair.first_gate:
                    waiting += [side >> 1 for side in pair.gates[signal - pair.first_gate]]
        for signal in sorted(missing):  # both sides of a gate stand before it
            if later and pair.inputs < signal < pair.first_gate:
                words[signal] = self.word(pair.next[signal - 1 - pair.inputs])  # what this cycle makes of a register
                continue
            words[signal] = word = self.new()
            if signal >= pair.first_gate:
                a, b = (words[side >> 1] * (-1 if side & 1 else 1) for side in pair.gates[signal - pair.first_gate])
                for clause in ([-word, a], [-word, b], [word, -a, -b]):
                    self.solver.add_clause(clause)
        return words[literal >> 1] * (-1 if literal & 1 else 1)

    def always(self, clause):
        self.solver.add_clause([self.word(literal) for literal in clause])

    def holds_at_first(self, clause):
        """True when a statement holds in every state in which a run can begin."""
        return not self.solver.solve(assumptions=[*self.first, *(-self.word(literal) for literal in clause)])


def induction(pair, candidates, facts, never):
    """Candidates that hold in every state of every run in which the output `never` is always 0, not always all that do. A
    statement is a tuple of literals, at least one of which is true. The facts are statements that are known to hold. Returns the solver as
    well, with a variable for each candidate that switches it on."""
    question = Question(pair)
    for fact in facts:
        question.always(fact)
    question.always((pair.output[never] ^ 1,))
    left = [c for c in candidates if question.holds_at_first(c)]
    holds, broken = {}, {}
    for c in left:
        holds[c], broken[c] = question.new(), question.new()
        question.solver.add_clause([-holds[c], *map(question.word, c)])
        for literal in c:
            question.solver.add_clause([-broken[c], -question.word(literal, later=1)])
    while left:
        # Is there a state in which all of them hold, and one of them does not in the next cycle?
        one_breaks = question.new()
        question.solver.add_clause([-one_breaks, *(broken[c] for c in left)])
        if not question.solver.solve(assumptions=[one_breaks, *(holds[c] for c in left)]):
            break
        answer = {word for word in question.solver.get_model() if word > 0}
        left = [c for c in left if any((word > 0) == (abs(word) in answer)
                                       for word in (question.word(literal, later=1) for literal in c))]
        question.solver.add_clause([-one_breaks])
    return left, question, [holds[c] for c in left]


def one_is_true(literals, false, size):
    """Which literals of different registers, up to `size` of them, are never false together in the random runs. The list
    holds each register's two literals side by side. What contains a shorter statement is left out."""
    table = numpy.array([false(literal) for literal in literals])
    found, unfinished = set(), [(k,) for k in range(len(literals))]
    for _ in range(size - 1):
        longer = []
        for chosen in unfinished:
            states = numpy.bitwise_and.reduce(table[list(chosen)])
            where = numpy.flatnonzero(states)
            next_register = (chosen[-1] | 1) + 1
            together = (table[next_register:, where] & states[where]).any(axis=1)
            for k, happens in enumerate(together, next_register):
                if happens:
                    longer.append((*chosen, k))
                elif not any(shorter in found for shorter in itertools.combinations((*chosen, k), len(chosen))):
                    found.add((*chosen, k))
        unfinished = longer
    return [tuple(literals[k] for k in chosen) for chosen in sorted(found)]


def suggestions(pair, states):
    """Statements about one copy that fit all states of the random runs."""
    states = numpy.fromfile(states, dtype=numpy.uint64).reshape(-1, pair.registers, 8)
    states = states.transpose(1, 0, 2).reshape(pair.registers, -1)

    def false(literal):
        state = states[pair.register(literal)]
        return state if literal & 1 else ~state

    always = [(literal,) for n in pair.first for literal in (pair.literal(n), pair.literal(n) ^ 1) if not false(literal).any()]
    constant = {pair.register(literal) for literal, in always}
    words = defaultdict(list)
    for n in pair.first:
        words[split(pair.name(n))[0]].append(n)

    def registers(bits):
        return [n for word in words.values() if len(word) <= bits for n in word if n not in constant]

    more = [pair.register(literal) for name, literal in pair.output.items() if name.startswith("control[")]
    both = [[pair.literal(n) ^ opposite for n in chosen for opposite in (0, 1)]
            for chosen in (registers(CONTROL) + [n for n in more if n not in constant], registers(COUNTER))]
    return always + list(dict.fromkeys(one_is_true(both[0], false, 2) + one_is_true(both[1], false, 3)))


def split(name):
    """The word and the bit of a name such as a.b[7]."""
    word, _, bit = name.removesuffix("]").rpartition("[") if name.endswith("]") else (name, "", "")
    return word, bit


def by_words(names):
    """Names of single bits, with the bits of one word together, for example a[31:2,0]."""
    found = defaultdict(list)
    for word, bit in map(split, names):
        found[word] += [int(bit)] if bit else []
    out = []
    for word, bits in sorted(found.items()):
        runs = []
        for bit in sorted(bits, reverse=True):
            if runs and runs[-1][1] == bit + 1:
                runs[-1][1] = bit
            else:
                runs.append([bit, bit])
        ranges = ",".join(f"{high}:{low}" if high > low else f"{high}" for high, low in runs)
        out.append(f"{word}[{ranges}]" if bits else word)
    return out


def statements(pair, one_copy, wires, different):
    """What the proof rests on, as text. Together with the claim these statements prove themselves."""
    def bits(value):
        return by_words(pair.name(pair.register(literal)) for literal, in (c for c in one_copy if len(c) == 1) if literal & 1 != value)

    def side(literal):
        return ("not " if literal & 1 else "") + pair.name(pair.register(literal))

    return "\n".join([
        "# in each copy, always 0", *bits(0), "", "# in each copy, always 1", *bits(1), "",
        "# in each copy, at least one of these", *sorted(" or ".join(map(side, c)) for c in one_copy if len(c) > 1), "",
        *(["# outputs of the pair that are always 1", *wires, ""] if wires else []),
        "# may differ between the copies, all other registers with influence are equal", *by_words(pair.name(n) for n in different)]) + "\n"


def random_runs(name, description):
    """Build the circuit and let both copies run on other data. Returns the path of the circuit, a file with states of runs
    in which both read the same data, and what the runs with other data have shown."""
    path = circuit.build(name, description)
    program, states = path.parent / "runs", path.parent / "states"
    subprocess.run(["gcc", "-std=gnu17", "-O3", "-march=native", "-o", program, circuit.HERE / "runs.c"], check=True)
    subprocess.run([program, path, str(SAME), "same", states], check=True, capture_output=True)
    other = subprocess.run([program, path, str(OTHER), "other"], check=True, capture_output=True, text=True)
    return path, states, json.loads(other.stdout)


def prove(name):
    """Everything about one core: the numbers for results/cores.json, and the text of its statements."""
    path, states, runs = random_runs(name, circuit.CORES[name])
    pair = Pair(path)
    one_copy, *_ = induction(pair, suggestions(pair, states), [], "left_out")
    facts = one_copy + [pair.in_second_copy(c) for c in one_copy]
    equal = [(pair.literal(a) ^ opposite, pair.literal(b) ^ opposite ^ 1)
             for a, b in pair.partner.items() if a != b for opposite in (0, 1)]
    wires = {(pair.output[name],): name for name in WIRES if name in pair.output}
    both, question, on = induction(pair, [*wires, *equal], facts, "apart")
    different = sorted({pair.register(c[0]) for c in set(equal) - set(both)})

    def possible(output, value=1):
        return question.solver.solve(assumptions=[question.word(pair.output[output] ^ 1 ^ value), *on])

    numbers = {
        "registers of one copy": sum(any(name.startswith("copy") for name in pair.names[n]) for n in pair.first),
        "always the same value": sum(len(c) == 1 for c in one_copy),
        "statements about control bits": sum(len(c) > 1 for c in one_copy),
        "registers that may differ": len(different),
        "a difference is possible": possible("differ"),
        "the mode can be off": possible("mode_on", 0),
        "a branch can go both ways": possible("both_ways"),
        **({"two divisions can do different steps": possible("other_steps")} if "other_steps" in pair.output else {}),
        "random runs": runs}
    return numbers, statements(pair, one_copy, [name for wire, name in wires.items() if wire in both], different)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    everything = circuit.CORES | circuit.CONTROLS
    parser.add_argument("cores", nargs="*", metavar="core", default=list(everything), help=", ".join(everything))
    parser.add_argument("--check", action="store_true", help="compare with the committed files, write nothing")
    options = parser.parse_args()
    table = RESULTS / "cores.json"
    numbers = json.loads(table.read_text()) if table.exists() else {}
    for name in options.cores:
        path, text = RESULTS / "statements" / f"{name}.txt", None
        if name in circuit.CORES:
            print(f"{name}: the proof takes some minutes", flush=True)
            found, text = prove(name)
        else:
            print(f"{name}: random runs only", flush=True)
            *_, runs = random_runs(name, circuit.CONTROLS[name])
            found = {"random runs": runs}
        if not options.check:
            numbers[name] = found
            if text:
                path.parent.mkdir(exist_ok=True)
                path.write_text(text)
        elif numbers[name] != found or text and path.read_text() != text:
            raise SystemExit(f"{name} differs from the committed results: {json.dumps(found, indent=1)}")
        print(json.dumps(found, indent=1))
    if not options.check:
        table.write_text(json.dumps({name: numbers[name] for name in everything if name in numbers}, indent=1) + "\n")


if __name__ == "__main__":
    main()
