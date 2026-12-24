"""A functional model of RV32IMC without `fence`, `ecall` and `ebreak`. It knows what an instruction does,
never how long it takes.

The model gives the instruction traces on which the cost rule works, so the rule cannot see a
cycle count. The same traces are compared with the addresses that every simulated core retires.
"""
from typing import NamedTuple

from . import layout

MASK = 0xFFFFFFFF


def signed(value, bits=32):
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


class Instruction(NamedTuple):
    address: int
    size: int    # 2 for a compressed instruction, 4 otherwise
    name: str    # the full-width instruction that a compressed one stands for
    rd: int
    rs1: int
    rs2: int
    imm: int

    @property
    def kind(self):
        return KIND[self.name]

    @property
    def end(self):
        return self.address + self.size


KIND = {
    **dict.fromkeys(("beq", "bne", "blt", "bge", "bltu", "bgeu"), "branch"),
    **dict.fromkeys(("jal", "jalr"), "jump"),
    **dict.fromkeys(("lb", "lh", "lw", "lbu", "lhu"), "load"),
    **dict.fromkeys(("sb", "sh", "sw"), "store"),
    **dict.fromkeys(("mul", "mulh", "mulhsu", "mulhu"), "mul"),
    **dict.fromkeys(("div", "divu", "rem", "remu"), "div"),
    **dict.fromkeys(("lui", "auipc", "addi", "slti", "sltiu", "xori", "ori", "andi", "slli", "srli",
                     "srai", "add", "sub", "sll", "slt", "sltu", "xor", "srl", "sra", "or", "and"),
                    "alu"),
}

BRANCH = {0: "beq", 1: "bne", 4: "blt", 5: "bge", 6: "bltu", 7: "bgeu"}
LOAD = {0: "lb", 1: "lh", 2: "lw", 4: "lbu", 5: "lhu"}
STORE = {0: "sb", 1: "sh", 2: "sw"}
OP_IMM = {0: "addi", 2: "slti", 3: "sltiu", 4: "xori", 6: "ori", 7: "andi"}
OP = {(0, 0): "add", (32, 0): "sub", (0, 1): "sll", (0, 2): "slt", (0, 3): "sltu", (0, 4): "xor",
      (0, 5): "srl", (32, 5): "sra", (0, 6): "or", (0, 7): "and",
      (1, 0): "mul", (1, 1): "mulh", (1, 2): "mulhsu", (1, 3): "mulhu",
      (1, 4): "div", (1, 5): "divu", (1, 6): "rem", (1, 7): "remu"}


class Undecodable(Exception):
    """The bytes are no RV32IMC instruction that this model knows."""


def field(word, *pieces):
    """Collect an immediate. Each piece is (highest bit, lowest bit, position in the value)."""
    return sum((word >> low & ((1 << (high - low + 1)) - 1)) << position
               for high, low, position in pieces)


def decode(word, address):
    """Decode the instruction in the low bits of a 32-bit word that was read at an address."""
    if word & 3 != 3:
        return _decode_compressed(word & 0xFFFF, address)
    opcode, f3, f7 = word & 0x7F, word >> 12 & 7, word >> 25
    rd, rs1, rs2 = word >> 7 & 31, word >> 15 & 31, word >> 20 & 31
    imm_i = signed(word >> 20, 12)

    def make(name, rd=0, rs1=0, rs2=0, imm=0):
        return Instruction(address, 4, name, rd, rs1, rs2, imm)

    if opcode == 0x37:
        return make("lui", rd, imm=word & 0xFFFFF000)
    if opcode == 0x17:
        return make("auipc", rd, imm=word & 0xFFFFF000)
    if opcode == 0x6F:
        return make("jal", rd,
                    imm=signed(field(word, (31, 31, 20), (19, 12, 12), (20, 20, 11), (30, 21, 1)), 21))
    if opcode == 0x67 and f3 == 0:
        return make("jalr", rd, rs1, imm=imm_i)
    if opcode == 0x63 and f3 in BRANCH:
        return make(BRANCH[f3], rs1=rs1, rs2=rs2,
                    imm=signed(field(word, (31, 31, 12), (7, 7, 11), (30, 25, 5), (11, 8, 1)), 13))
    if opcode == 0x03 and f3 in LOAD:
        return make(LOAD[f3], rd, rs1, imm=imm_i)
    if opcode == 0x23 and f3 in STORE:
        return make(STORE[f3], rs1=rs1, rs2=rs2, imm=signed(field(word, (31, 25, 5), (11, 7, 0)), 12))
    if opcode == 0x13:
        if f3 in OP_IMM:
            return make(OP_IMM[f3], rd, rs1, imm=imm_i)
        name = {(0, 1): "slli", (0, 5): "srli", (32, 5): "srai"}.get((f7, f3))
        if name:
            return make(name, rd, rs1, imm=rs2)
    if opcode == 0x33 and (f7, f3) in OP:
        return make(OP[f7, f3], rd, rs1, rs2)
    raise Undecodable(f"{word:08x} at {address:08x}")


def _decode_compressed(half, address):
    quadrant, f3 = half & 3, half >> 13
    full_rd, full_rs2 = half >> 7 & 31, half >> 2 & 31
    short_high, short_low = 8 + (half >> 7 & 7), 8 + (half >> 2 & 7)
    imm6 = signed(field(half, (12, 12, 5), (6, 2, 0)), 6)
    shift = field(half, (12, 12, 5), (6, 2, 0))
    word_offset = field(half, (5, 5, 6), (12, 10, 3), (6, 6, 2))
    jump = signed(field(half, (12, 12, 11), (8, 8, 10), (10, 9, 8), (6, 6, 7), (7, 7, 6), (2, 2, 5),
                        (11, 11, 4), (5, 3, 1)), 12)

    def make(name, rd=0, rs1=0, rs2=0, imm=0):
        return Instruction(address, 2, name, rd, rs1, rs2, imm)

    if quadrant == 0:
        if f3 == 0 and half >> 5:
            return make("addi", short_low, 2,
                        imm=field(half, (10, 7, 6), (12, 11, 4), (5, 5, 3), (6, 6, 2)))
        if f3 == 2:
            return make("lw", short_low, short_high, imm=word_offset)
        if f3 == 6:
            return make("sw", rs1=short_high, rs2=short_low, imm=word_offset)
    elif quadrant == 1:
        if f3 == 0:
            return make("addi", full_rd, full_rd, imm=imm6)
        if f3 == 1:
            return make("jal", 1, imm=jump)
        if f3 == 2:
            return make("addi", full_rd, 0, imm=imm6)
        if f3 == 3 and full_rd == 2 and imm6:
            return make("addi", 2, 2, imm=signed(field(half, (12, 12, 9), (4, 3, 7), (5, 5, 6), (2, 2, 5),
                                                       (6, 6, 4)), 10))
        if f3 == 3 and imm6:
            return make("lui", full_rd, imm=imm6 << 12 & MASK)
        if f3 == 4:
            action = half >> 10 & 3
            if action < 2 and not half >> 12 & 1:
                return make(("srli", "srai")[action], short_high, short_high, imm=shift)
            if action == 2:
                return make("andi", short_high, short_high, imm=imm6)
            if action == 3 and not half >> 12 & 1:
                return make(("sub", "xor", "or", "and")[half >> 5 & 3], short_high, short_high, short_low)
        if f3 == 5:
            return make("jal", 0, imm=jump)
        if f3 in (6, 7):
            return make(("beq", "bne")[f3 - 6], rs1=short_high, rs2=0,
                        imm=signed(field(half, (12, 12, 8), (6, 5, 6), (2, 2, 5), (11, 10, 3), (4, 3, 1)), 9))
    elif quadrant == 2:
        if f3 == 0 and not half >> 12 & 1:
            return make("slli", full_rd, full_rd, imm=shift)
        if f3 == 2 and full_rd:
            return make("lw", full_rd, 2, imm=field(half, (3, 2, 6), (12, 12, 5), (6, 4, 2)))
        if f3 == 4:
            if not half >> 12 & 1:
                if full_rs2:
                    return make("add", full_rd, 0, full_rs2)
                if full_rd:
                    return make("jalr", 0, full_rd)
            elif full_rs2:
                return make("add", full_rd, full_rd, full_rs2)
            elif full_rd:
                return make("jalr", 1, full_rd)
        if f3 == 6:
            return make("sw", rs1=2, rs2=full_rs2, imm=field(half, (8, 7, 6), (12, 9, 2)))
    raise Undecodable(f"{half:04x} at {address:08x}")


class Step(NamedTuple):
    """One executed instruction, where it went on, and whether it was a branch that was taken.

    A branch to the next instruction ends at the same address either way, but can cost differently,
    so the direction is recorded and not derived from the address. `secret` says whether a source
    register was computed from a secret. For a store only the register of the address counts."""
    instruction: Instruction
    next: int
    taken: bool
    secret: bool
    data: int = None  # the address that a load or store uses


class WrongPath(Exception):
    """The program left the memory or did not come back."""


class Machine:
    """Registers and memory of one hart, laid out like the memory of the test bench.

    Next to every register and every byte of memory it keeps one bit that says whether the value
    was computed from a secret. The bit follows the data. It does not follow a branch: what one arm
    takes from public values is not marked. Branches on a secret are what the caller looks for."""

    def __init__(self, segments):
        self.memory = bytearray(layout.RAM_SIZE)
        self.registers = [0] * 32
        self.secret_registers = [False] * 32
        self.secret_bytes = set()
        self.decoded = {}
        for address, data in segments:
            self.write_bytes(address, data)

    def _offset(self, address, size):
        offset = address - layout.RAM_BASE
        if not 0 <= offset <= layout.RAM_SIZE - size:
            raise WrongPath(f"access to {address:08x}")
        return offset

    def write_bytes(self, address, data):
        offset = self._offset(address, len(data))
        self.memory[offset:offset + len(data)] = data

    def read_bytes(self, address, size):
        offset = self._offset(address, size)
        return bytes(self.memory[offset:offset + size])

    def fetch(self, address):
        instruction = self.decoded.get(address)
        if instruction is None:
            word = int.from_bytes(self.read_bytes(address, 4), "little")
            instruction = self.decoded[address] = decode(word, address)
        return instruction

    def call(self, entry, arguments, return_address, limit=100_000):
        """Run a function until it returns. Gives the list of steps, a0 holds the result."""
        x = self.registers
        x[1], x[2] = return_address, layout.STACK_TOP
        x[10:10 + len(arguments)] = [a & MASK for a in arguments]
        steps, pc = [], entry
        while pc != return_address:
            step = self._execute(self.fetch(pc))
            steps.append(step)
            pc = step.next
            if len(steps) > limit:
                raise WrongPath("the function does not return")
        return steps

    def _execute(self, i):
        x, marks = self.registers, self.secret_registers
        a, b, kind, name = x[i.rs1], x[i.rs2], i.kind, i.name
        secret = marks[i.rs1] or marks[i.rs2]
        following, taken, address, value, value_secret = i.end, False, None, None, secret
        if kind == "alu":
            value = self._alu(i, a, b)
        elif kind == "branch":
            taken = COMPARE[name](a, b)
            if taken:
                following = i.address + i.imm & MASK
        elif kind == "load":
            secret = marks[i.rs1]
            address, size = a + i.imm & MASK, SIZE[name[1]]
            value = int.from_bytes(self.read_bytes(address, size), "little")
            if name in ("lb", "lh"):
                value = signed(value, 8 * size) & MASK
            value_secret = secret or not self.secret_bytes.isdisjoint(range(address, address + size))
        elif kind == "store":
            secret = marks[i.rs1]
            address, size = a + i.imm & MASK, SIZE[name[1]]
            self.write_bytes(address, (b & (1 << 8 * size) - 1).to_bytes(size, "little"))
            mark = self.secret_bytes.update if secret or marks[i.rs2] else self.secret_bytes.difference_update
            mark(range(address, address + size))
        elif kind == "jump":
            secret = marks[i.rs1]
            value, value_secret = i.end, False
            following = (i.address + i.imm if name == "jal" else a + i.imm & ~1) & MASK
        else:
            value = MULTIPLY[name](a, b) & MASK
        if value is not None and i.rd:
            x[i.rd], marks[i.rd] = value, value_secret
        return Step(i, following, taken, secret, address)

    @staticmethod
    def _alu(i, a, b):
        name = i.name
        if name == "lui":
            return i.imm
        if name == "auipc":
            return i.address + i.imm & MASK
        if name in ("addi", "slti", "sltiu", "xori", "ori", "andi", "slli", "srli", "srai"):
            name, b = {"sltiu": "sltu"}.get(name, name[:-1]), i.imm & MASK
        return ALU[name](a, b) & MASK


SIZE = {"b": 1, "h": 2, "w": 4}

COMPARE = {
    "beq": lambda a, b: a == b,
    "bne": lambda a, b: a != b,
    "blt": lambda a, b: signed(a) < signed(b),
    "bge": lambda a, b: signed(a) >= signed(b),
    "bltu": lambda a, b: a < b,
    "bgeu": lambda a, b: a >= b,
}

ALU = {
    "add": lambda a, b: a + b,
    "sub": lambda a, b: a - b,
    "slt": lambda a, b: signed(a) < signed(b),
    "sltu": lambda a, b: a < b,
    "xor": lambda a, b: a ^ b,
    "or": lambda a, b: a | b,
    "and": lambda a, b: a & b,
    "sll": lambda a, b: a << (b & 31),
    "srl": lambda a, b: a >> (b & 31),
    "sra": lambda a, b: signed(a) >> (b & 31),
}


def _divide(a, b):
    """Division that rounds towards zero, with the results that RISC-V fixes for a zero divisor."""
    if b == 0:
        return -1, a
    quotient = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
    return quotient, a - quotient * b


MULTIPLY = {
    "mul": lambda a, b: a * b,
    "mulh": lambda a, b: signed(a) * signed(b) >> 32,
    "mulhsu": lambda a, b: signed(a) * b >> 32,
    "mulhu": lambda a, b: a * b >> 32,
    "div": lambda a, b: _divide(signed(a), signed(b))[0],
    "divu": lambda a, b: _divide(a, b)[0],
    "rem": lambda a, b: _divide(signed(a), signed(b))[1],
    "remu": lambda a, b: _divide(a, b)[1],
}
