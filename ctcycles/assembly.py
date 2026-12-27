"""The short programs as assembly text: single instructions, the sweep of the rule, equal arms, random programs, controls and
operand tests. tools/make_assembly.py turns the text into machine code."""
import itertools
import random

from . import layout, programs

SEED = 20261222


def compressed(line):
    return ".option rvc", line


def full(line):
    return ".option norvc", line


def by_width(width, short, long):
    return compressed(short) if width == 2 else full(long)


# ---------------------------------------------------------------- the cost of single instructions

def cost_programs():
    """Each program is up to four instructions and a return. The empty program is the return alone."""
    ret = compressed("c.jr ra")
    use, other = compressed("c.add a3, a2"), compressed("c.add a3, a1")
    here = {
        "empty": [],
        "alu.2": [compressed("c.addi a2, 1")],
        "alu.4": [full("addi a2, a2, 1")],
        "load.other.2": [compressed("c.lw a2, 0(a1)"), other],
        "load.used.2": [compressed("c.lw a2, 0(a1)"), use],
        "load.used.4": [full("lw a2, 0(a1)"), use],
        "store.2": [compressed("c.sw a2, 0(a1)")],
        "store.4": [full("sw a2, 0(a1)")],
        "load.load": [compressed("c.lw a2, 0(a1)"), compressed("c.lw a3, 4(a1)")],
        "load.stored": [compressed("c.lw a2, 0(a1)"), compressed("c.sw a2, 4(a1)")],
        "store.load": [compressed("c.sw a2, 0(a1)"), compressed("c.lw a3, 4(a1)")],
        "multiply": [full("mul a2, a3, a1")],
        "multiply.used": [full("mul a2, a3, a1"), use],
    }
    # A jump to a register that one of the last two executed instructions wrote.
    frame = [compressed("c.addi sp, -16"), compressed("c.swsp ra, 12(sp)"), compressed("c.lwsp ra, 12(sp)")]
    move, jump_back = compressed("c.mv a5, ra"), compressed("c.jr a5")
    here |= {
        "return.loaded": frame,
        "return.loaded-earlier": [*frame, compressed("c.addi sp, 16")],
        "return.moved": [move, jump_back],
        "return.moved-earlier": [move, compressed("c.nop"), jump_back],
        "return.multiplied": [compressed("c.li a5, 1"), full("mul a5, a5, ra"), jump_back],
        "return.linked": [full("jal t0, 1f"), ret, "1:", compressed("c.jr t0")],
    }
    for width, jump in ((2, "c.j 1f"), (4, "jal x0, 1f")):
        for target, after in ((2, compressed("c.addi a2, 1")), (4, full("addi a2, a2, 1"))):
            here[f"jump.{width}.to.{target}"] = [by_width(width, jump, jump), "1:", after]
    return {f"cost.{name}": ("buffer", [*body, ret]) for name, body in here.items()}


# ---------------------------------------------------------------- the sweep

def sweep_programs():
    """A branch on the secret that skips 0 to 8 single-cycle instructions. The start address, the widths and the number of
    skipped instructions decide what is word aligned."""
    out = {}
    for branch in (2, 4):
        for target in (2, 4):
            for width in (2, 4):
                for skipped in range(0 if width == 2 else 1, 9):  # skipping nothing has no width
                    body = [by_width(branch, "c.beqz a0, 1f", "beq a0, x0, 1f")]
                    body += [by_width(width, "c.addi a2, 1", "addi a2, a2, 1")] * skipped
                    body += ["1:", by_width(target, "c.addi a3, 1", "addi a3, a3, 1"), compressed("c.jr ra")]
                    out[f"sweep.{branch}.{skipped}x{width}.{target}"] = "decision", body
    return out


# ---------------------------------------------------------------- two equal arms

# What an arm is made of, by letter. A capital letter is a wide instruction.
PARTS = {"a": compressed("c.addi a2, 1"), "A": full("addi a2, a2, 1"), "l": compressed("c.lw a3, 0(a1)"),
         "L": full("lw a3, 0(a1)"), "u": compressed("c.add a2, a3"), "M": full("mul a2, a2, a1"),
         "D": full("divu a5, a2, a1"), "H": full("mulhu a5, a2, a1")}
# The same parts, but a2 and a4 have changed places, and so have a3 and a5. The constants and the offsets are others, too.
RENAMED = {"a": compressed("c.addi a4, 2"), "A": full("addi a4, a4, 2"), "l": compressed("c.lw a5, 4(a1)"),
           "L": full("lw a5, 4(a1)"), "u": compressed("c.add a4, a5"), "M": full("mul a4, a4, a1"),
           "D": full("divu a3, a4, a1"), "H": full("mulhu a3, a4, a1")}
SHAPES = (*("".join(s) for n in (1, 2, 3) for s in itertools.product("aA", repeat=n)),
          "lu", "Lu", "al", "AL", "lau", "ALu", "Ma", "aMu", "AluMa", "aLuAlu",
          # These hold most cores up.
          "Lluu", "lulululululua", "DAA", "DH", "Da", "HHaH")
AHEAD = 16  # half-words, more than any core here fetches ahead


def two_arms(shape, first, second, after, parts=PARTS):
    """A branch on the secret between two arms, each with a jump at its end. The arm that falls through begins at `first` and the
    other one, which is made of `parts`, at `second`, modulo 8. The padding stands before the branch and after the jumps, so no
    path executes more of it than the other. `after` nops stand after both arms as well."""
    nop, jump = compressed("c.nop"), compressed("c.j 1f")
    end = ["1:", compressed("c.add a0, a2"), compressed("c.jr ra")]

    def padding(at, wanted):
        return [nop] * ((wanted - at) % 8 // 2)

    def arm(made_of):
        return [*(made_of[letter] for letter in shape), jump, *[nop] * after]

    size = sum(4 if letter.isupper() else 2 for letter in shape) + 2 + 2 * after
    return [*padding(2, first), compressed("c.beqz a0, 2f"), *arm(PARTS), *padding(first + size, second),
            "2:", *arm(parts), *padding(second + size, 0), *end]


def arm_programs():
    """Two arms that hold the same instructions. The name says where the arm that falls through and the other arm begin, modulo 8.
    In the programs with "alike" at the end the same words stand after both arms, too."""
    out = {}
    for shape in SHAPES:
        for first in range(0, 8, 2):
            for second in range(0, 8, 2):
                out[f"arms.{shape}.{first}.{second}"] = "arms", two_arms(shape, first, second, 0)
            out[f"arms.{shape}.{first}.{first}.alike"] = "arms", two_arms(shape, first, first, AHEAD)
    return out


def renamed_arm_programs():
    """Two arms of which the second is the first one with its registers renamed, at the same address modulo 8 and with the
    same words after both. They have no tables, tests/test_bench.py measures them."""
    return {f"renamed.{shape}.{at}": ("arms", two_arms(shape, at, at, AHEAD, RENAMED))
            for shape in SHAPES for at in range(0, 8, 2)}


def row_programs():
    """The two arms of ct_add128, 16 times in a row: a comparison and a jump, or a load and a comparison. They have equally many
    instructions, and with the mode on they take the same time. ctcycles/dummies.py runs them with dummy instructions as well."""
    compare = full("sltu a4, a2, a3")
    branch = [full("beq a0, x0, 1f"), compare, compressed("c.j 2f"), "1:", compressed("c.lw a3, 0(a1)"), compare, "2:"]
    return {"row.ct_add128": ("arms", [*branch * 16, compressed("c.jr ra")])}


# ---------------------------------------------------------------- random programs

RANDOM_PROGRAMS = 300
RANDOM_SEED = 20261223


def random_programs(seed=RANDOM_SEED, count=RANDOM_PROGRAMS):
    """Pieces of arithmetic, loads and stores, with a branch, a jump, a call or nothing after each. All of them lead forward.
    About half of the programs have a loop around some pieces. Its counter ends it, unless a branch or a jump leaves it earlier.
    The programs come in 27 styles: how long the pieces are, how many of the instructions are narrow, and how often a loaded value
    is needed at once. With up to one extra cycle per fetch, long narrow pieces with many stalls let Ibex opentitan fetch far
    ahead."""
    r = random.Random(seed)

    def body(name):
        longest, narrow, pairs = r.choice((3, 8, 20)), r.choice((0.3, 0.6, 1)), r.choice((0, 0.4, 0.8))
        registers = ("a2", "a3", "a4", "a5") if narrow == 1 else ("a2", "a3", "a4", "a5", "t1", "t2")
        blocks, leaves = r.randrange(2, 12 if longest == 3 else 5), 0
        first = r.randrange(blocks)
        loop = range(first, r.randrange(first, min(first + 3, blocks)) + 1) if r.random() < 0.5 else ()

        def either(line):
            return (compressed if r.random() < narrow else full)(line)

        def piece(size):
            lines = []
            while len(lines) < size:
                to, by = r.choice(registers), r.choice(registers)
                offset, base = 4 * r.randrange(4), r.choice(("a1", "sp"))
                memory = f"{offset}({base})"
                if r.random() < 0.05:  # a load that overwrites its own address
                    lines += [f"mv {to}, {base}", f"lw {to}, {offset}({to})"]
                elif r.random() < pairs:
                    lines += [f"lw {to}, {memory}", r.choice((
                        f"add {by}, {by}, {to}", f"mv {by}, {to}", f"addi {to}, {to}, 1", f"sw {to}, {memory}"))]
                else:
                    lines.append(r.choice((
                        f"addi {to}, {by}, {r.randrange(-30, 30)}", f"add {to}, {to}, {by}", f"mv {to}, {by}",
                        f"xor {to}, {by}, {to}", f"sltu {to}, {by}, {to}", f"mul {to}, {by}, {to}",
                        f"lw {to}, {memory}", f"lbu {to}, {memory}", f"sw {by}, {memory}", f"sh {by}, {memory}")))
            return map(either, lines)

        out = [full("addi sp, sp, -32"), full("sw ra, 28(sp)"),
               *(full(f"sw {register}, {4 * n}(sp)") for n, register in enumerate(("a0", "a1", "a2", "a3"))),
               *(full(f"li {register}, {n}") for n, register in enumerate(registers))]
        if loop:
            out += [full("sw s0, 24(sp)"), full(f"li s0, {r.randrange(2, 5)}")]
        for block in range(blocks):
            out += [f"{name}_{block}:", *piece(r.randrange(longest + 1))]
            forward = f"{name}_{r.randrange(block + 1, min(block + 3, blocks) + 1)}"
            end = r.random()
            if block in loop and r.random() < 0.3:
                out += [either("andi a5, s0, 1"), either(f"beqz a5, {name}_{loop[-1] + 1}")]
            elif end < 0.3:
                out += [either(f"andi a5, a0, {r.choice((1, 2))}"),
                        either(f"{r.choice(('beqz', 'bnez'))} a5, {forward}")]
            elif end < 0.6:
                compare, register = r.choice(("beq", "bne", "blt", "bgeu")), r.choice(registers)
                out += [either(f"{compare} {register}, {r.choice(('x0', 'a0', 'a4'))}, {forward}")]
            elif end < 0.75:
                out += [either(f"j {forward}")]
            elif end < 0.9:
                out += [either(f"jal ra, {name}_leaf_{leaves}")]
                leaves += 1
            if loop and block == loop[-1]:
                out += [either("addi s0, s0, -1"), either(f"bnez s0, {name}_{loop[0]}")]
        out += [f"{name}_{blocks}:", *([either("lw s0, 24(sp)")] if loop else []), either("lw ra, 28(sp)"),
                *piece(r.randrange(2)), either("addi sp, sp, 32"), either("ret")]
        for leaf in range(leaves):
            out += [f"{name}_leaf_{leaf}:", *piece(r.randrange(3)), either("ret")]
        return out

    return {f"random.{n}": ("random", body(f".L{n}")) for n in range(count)}


# ---------------------------------------------------------------- controls

def control_programs():
    """Small programs for single effects, such as a branch with two equal arms or a division by the secret."""
    end = ["1:", compressed("c.add a0, a2"), compressed("c.jr ra")]
    work, jump, nop = compressed("c.addi a2, 1"), compressed("c.j 1f"), compressed("c.nop")

    def arms(padding):
        """if (secret) { work; jump over the other arm } else { work; padding }"""
        return [compressed("c.beqz a0, 2f"), work, jump, "2:", work, *[nop] * padding, *end]

    return {
        # No branch at all: the negative control.
        "control.branch-free": ("decision", [full("sub a0, x0, a0"), compressed("c.and a0, a1"),
                                             compressed("c.jr ra")]),
        # A branch to the next instruction. Both ways execute the same instructions.
        "control.branch-to-next": ("decision", [compressed("c.beqz a0, 1f"), *end]),
        # Two arms of three cycles each while memory answers at once: one addition and one jump, or one addition and two nops.
        "control.equal-arms": ("decision", arms(2)),
        # The same arms with one or two nops fewer in the arm that the branch jumps to. This is padding by the clock, for a core
        # on which a taken branch costs more.
        "control.padded-for-one": ("decision", arms(1)),
        "control.padded-for-two": ("decision", arms(0)),
        # One arm is padded with a branch that is always taken, as in the example branch-padding of
        # Chroniton (github.com/anishathalye/chroniton). Then each path has one taken branch. While memory answers at once, both
        # take the same time on every core on which a branch that falls through costs as much as a nop.
        "control.padded-with-a-branch": ("decision", [
            compressed("c.beqz a0, 2f"), work, full("beq x0, x0, 1f"), "1:", compressed("c.jr ra"),
            "2:", work, nop, compressed("c.jr ra")]),
        # Instructions whose own time can depend on a secret operand.
        "control.divide": ("operands", [full("divu a0, a1, a0"), compressed("c.jr ra")]),
        "control.multiply-high": ("operands", [full("mulh a0, a1, a0"), compressed("c.jr ra")]),
        # A word read from an address that is word aligned or not, depending on the secret.
        "control.misaligned-load": ("offset", [compressed("c.add a0, a1"), compressed("c.lw a0, 0(a0)"),
                                               compressed("c.jr ra")]),
    }


# ---------------------------------------------------------------- instructions with any operands

REGISTER = ("add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and", "mul", "mulh", "mulhsu",
            "mulhu", "div", "divu", "rem", "remu")
IMMEDIATE = {"addi": 1365, "slti": -7, "sltiu": 1365, "xori": -1, "ori": 85, "andi": 1023, "slli": 13,
             "srli": 7, "srai": 7}
SHORT = {"c.addi": "a0, 13", "c.srli": "a0, 7", "c.srai": "a0, 7", "c.andi": "a0, 13", "c.sub": "a0, a1",
         "c.xor": "a0, a1", "c.or": "a0, a1", "c.and": "a0, a1", "c.slli": "a0, 13", "c.mv": "a0, a1",
         "c.add": "a0, a1"}
WITHOUT_OPERAND = {"lui": "a0, 74565", "auipc": "a0, 74565", "c.lui": "a0, 21", "c.nop": ""}
CONDITIONS = ("beq", "bne", "blt", "bge", "bltu", "bgeu")

# Instructions of the RISC-V extension Zkt that RV32IMC has.
ZKT = (*(n for n in REGISTER if n not in ("div", "divu", "rem", "remu")), *IMMEDIATE, *SHORT, *WITHOUT_OPERAND)


def operand_programs():
    """One instruction whose register operands are secret. If it has a result, the next instruction needs it at once."""
    use = [compressed("c.xor a0, a1"), compressed("c.jr ra")]
    out = {f"operand.{n}": [full(f"{n} a0, a0, a1"), *use] for n in REGISTER}
    out |= {f"operand.{n}": [full(f"{n} a0, a0, {value}"), *use] for n, value in IMMEDIATE.items()}
    out |= {f"operand.{n}": [compressed(f"{n} {text}"), *use] for n, text in SHORT.items()}
    out |= {f"operand.{n}": [(compressed if n[1] == "." else full)(f"{n} {text}"), *use]
            for n, text in WITHOUT_OPERAND.items()}
    out |= {f"operand.{n}": [full(f"{n} a0, a1, 1f"), "1:", *use] for n in CONDITIONS}
    out |= {f"operand.{n}": [compressed(f"{n} a0, 1f"), "1:", *use] for n in ("c.beqz", "c.bnez")}
    return {name: ("operands", body) for name, body in out.items()}


GROUPS = {"cost": cost_programs, "sweep": sweep_programs, "arms": arm_programs, "random": random_programs,
          "control": control_programs, "operand": operand_programs, "renamed": renamed_arm_programs,
          "row": row_programs}
# The names of the arms already say where they begin, so one start address is enough.
STARTS_OF = {group: (0,) if group in ("arms", "renamed", "row") else programs.STARTS for group in GROUPS}


def source(body):
    """The assembly text of one program."""
    lines = []
    for part in body:
        lines += [part] if isinstance(part, str) else part
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- inputs

EXTREMES = (0, 1, 2, 3, 0x7F, 0xFFFF, 0x10000, 0x55555555, 0xAAAAAAAA, 0x7FFFFFFF, 0x80000000, 0x80000001,
            0xFFFFFFFE, 0xFFFFFFFF)
RANDOM_PAIRS = 104


def operand_pairs():
    """All pairs of 14 structured values, then random pairs from a fixed seed: 300 in total."""
    generator = random.Random(SEED)
    return ([(a, b) for a in EXTREMES for b in EXTREMES]
            + [(generator.getrandbits(32), generator.getrandbits(32)) for _ in range(RANDOM_PAIRS)])


def functions():
    """The inputs of the programs above. They carry no expected outputs. Those come from the
    functional model, so a run compares the model with the core."""
    buffer = ((layout.BUFFER_BASE, bytes(range(16))),)

    def make(name, secret, cases, fill=()):
        return programs.Function(name, secret, (), tuple(
            programs.Input(f"i{n}", arguments, fill, (), None) for n, arguments in enumerate(cases)))

    return {f.name: f for f in (
        make("buffer", (), [(0, layout.BUFFER_BASE, 5, 7)], buffer),
        make("decision", (0,), [(0, 11, 5, 7), (1, 11, 5, 7)]),
        make("arms", (0,), [(0, layout.BUFFER_BASE, 5, 7), (1, layout.BUFFER_BASE, 5, 7)], buffer),
        make("random", (0,), [(secret, layout.BUFFER_BASE, 5, 7) for secret in range(4)], buffer),
        make("operands", (0, 1), operand_pairs()),
        make("offset", (0,), [(n, layout.BUFFER_BASE, 5, 7) for n in range(4)], buffer),
    )}
