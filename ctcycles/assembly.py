"""Programs of a few lines of assembly: the costs of single instructions, the sweep of the rule, the
controls and the operand tests. tools/make_assembly.py turns the text into machine code."""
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
    """Each program is one instruction, or two that depend on each other, and a return. The empty
    program gives the cost of the call itself."""
    ret = compressed("c.jr ra")
    use, other = compressed("c.add a3, a2"), compressed("c.add a3, a4")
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
        "multiply": [full("mul a2, a3, a4")],
        "multiply.used": [full("mul a2, a3, a4"), use],
    }
    # A jump to a register that was written just before. The return behind it is not reached.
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
    """A branch on the secret that skips 0 to 8 single-cycle instructions. The widths of the branch,
    of the skipped instructions and of the target decide what is word aligned."""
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


# ---------------------------------------------------------------- controls

def control_programs():
    """Programs whose answer is known before they run."""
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
        # Two arms of three cycles each: one addition and one jump, or one addition and two nops.
        "control.equal-arms": ("decision", arms(2)),
        # The same arms with one nop more in the arm that falls through, or one or two fewer in the
        # other. This is padding by the clock, for a core on which a taken branch costs more.
        "control.padded-for-one": ("decision", arms(1)),
        "control.padded-for-two": ("decision", arms(0)),
        # One arm is padded with a branch that is always taken, as in the example branch-padding of
        # Chroniton (github.com/anishathalye/chroniton). Then both paths pay for one taken branch, on
        # every core on which a branch that falls through costs as much as a nop.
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

# Instructions of the RISC-V extension Zkt that RV32IMC has, and those that only a mode can fix.
ZKT = (*(n for n in REGISTER if n not in ("div", "divu", "rem", "remu")), *IMMEDIATE, *SHORT, *WITHOUT_OPERAND)
DIVISION = ("div", "divu", "rem", "remu")


def operand_programs():
    """One instruction on two secret operands. The next instruction needs the result at once."""
    use = [compressed("c.xor a0, a1"), compressed("c.jr ra")]
    out = {f"operand.{n}": [full(f"{n} a0, a0, a1"), *use] for n in REGISTER}
    out |= {f"operand.{n}": [full(f"{n} a0, a0, {value}"), *use] for n, value in IMMEDIATE.items()}
    out |= {f"operand.{n}": [compressed(f"{n} {text}"), *use] for n, text in SHORT.items()}
    out |= {f"operand.{n}": [(compressed if n[1] == "." else full)(f"{n} {text}"), *use]
            for n, text in WITHOUT_OPERAND.items()}
    out |= {f"operand.{n}": [full(f"{n} a0, a1, 1f"), "1:", *use] for n in CONDITIONS}
    out |= {f"operand.{n}": [compressed(f"{n} a0, 1f"), "1:", *use] for n in ("c.beqz", "c.bnez")}
    return {name: ("operands", body) for name, body in out.items()}


GROUPS = {"cost": cost_programs, "sweep": sweep_programs, "control": control_programs,
          "operand": operand_programs}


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
        make("operands", (0, 1), operand_pairs()),
        make("offset", (0,), [(n, layout.BUFFER_BASE, 5, 7) for n in range(4)], buffer),
    )}
