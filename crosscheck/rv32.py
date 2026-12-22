"""Instruction-level interpreter for RV32IMC.

It knows nothing about cycles. Its purpose is to tell which instructions a program executes for a
given input, and which way every conditional branch goes.
"""

from array import array
from dataclasses import dataclass

WORD = 0xFFFFFFFF
RETURN_ADDRESS = 0xFFFFFFF0  # not a valid instruction address, reaching it ends the call


class IllegalInstruction(Exception):
    pass


def signed(value):
    return value - (1 << 32) if value & 0x80000000 else value


def field(word, high, low):
    return word >> low & (1 << high - low + 1) - 1


def sign_extend(value, bits):
    return value - (1 << bits) if value >> bits - 1 & 1 else value


@dataclass(frozen=True)
class Instruction:
    name: str
    rd: int = 0
    rs1: int = 0
    rs2: int = 0
    immediate: int = 0
    length: int = 4


BRANCHES = {
    "beq": lambda a, b: a == b,
    "bne": lambda a, b: a != b,
    "blt": lambda a, b: signed(a) < signed(b),
    "bge": lambda a, b: signed(a) >= signed(b),
    "bltu": lambda a, b: a < b,
    "bgeu": lambda a, b: a >= b,
}


def divide(a, b):
    if b == 0:
        return -1
    quotient = abs(signed(a)) // abs(signed(b))
    return -quotient if (a ^ b) >> 31 else quotient


def remainder(a, b):
    if b == 0:
        return a
    rest = abs(signed(a)) % abs(signed(b))
    return -rest if a >> 31 else rest


# Results are cut to 32 bits by the caller.
ARITHMETIC = {
    "add": lambda a, b: a + b,
    "sub": lambda a, b: a - b,
    "sll": lambda a, b: a << (b & 31),
    "slt": lambda a, b: signed(a) < signed(b),
    "sltu": lambda a, b: a < b,
    "xor": lambda a, b: a ^ b,
    "srl": lambda a, b: a >> (b & 31),
    "sra": lambda a, b: signed(a) >> (b & 31),
    "or": lambda a, b: a | b,
    "and": lambda a, b: a & b,
    "mul": lambda a, b: a * b,
    "mulh": lambda a, b: signed(a) * signed(b) >> 32,
    "mulhsu": lambda a, b: signed(a) * b >> 32,
    "mulhu": lambda a, b: a * b >> 32,
    "div": divide,
    "divu": lambda a, b: a // b if b else WORD,
    "rem": remainder,
    "remu": lambda a, b: a % b if b else a,
}

# Forms with an immediate operand, which is extended by its sign to 32 bits in all of them.
WITH_IMMEDIATE = {
    "addi": "add", "slli": "sll", "slti": "slt", "sltiu": "sltu", "xori": "xor", "srli": "srl",
    "srai": "sra", "ori": "or", "andi": "and",
}

LOADS = {"lb": (1, True), "lh": (2, True), "lw": (4, False), "lbu": (1, False), "lhu": (2, False)}
STORES = {"sb": 1, "sh": 2, "sw": 4}

# Names in the order of the field funct3.
REGISTER_OPERATIONS = ("add", "sll", "slt", "sltu", "xor", "srl", "or", "and")
IMMEDIATE_OPERATIONS = ("addi", "slli", "slti", "sltiu", "xori", "srli", "ori", "andi")
MULTIPLY_OPERATIONS = ("mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu")


def decode(word):
    """Decodes an instruction of 32 bits."""
    opcode, funct3, funct7 = field(word, 6, 0), field(word, 14, 12), field(word, 31, 25)
    rd, rs1, rs2 = field(word, 11, 7), field(word, 19, 15), field(word, 24, 20)
    i_immediate = sign_extend(field(word, 31, 20), 12)

    if opcode == 0x37:
        return Instruction("lui", rd, immediate=word & 0xFFFFF000)
    if opcode == 0x17:
        return Instruction("auipc", rd, immediate=word & 0xFFFFF000)
    if opcode == 0x6F:
        offset = (field(word, 31, 31) << 20 | field(word, 19, 12) << 12
                  | field(word, 20, 20) << 11 | field(word, 30, 21) << 1)
        return Instruction("jal", rd, immediate=sign_extend(offset, 21))
    if opcode == 0x67 and funct3 == 0:
        return Instruction("jalr", rd, rs1, immediate=i_immediate)
    if opcode == 0x63 and funct3 not in (2, 3):
        name = {0: "beq", 1: "bne", 4: "blt", 5: "bge", 6: "bltu", 7: "bgeu"}[funct3]
        offset = (field(word, 31, 31) << 12 | field(word, 7, 7) << 11
                  | field(word, 30, 25) << 5 | field(word, 11, 8) << 1)
        return Instruction(name, 0, rs1, rs2, sign_extend(offset, 13))
    if opcode == 0x03 and funct3 in (0, 1, 2, 4, 5):
        name = {0: "lb", 1: "lh", 2: "lw", 4: "lbu", 5: "lhu"}[funct3]
        return Instruction(name, rd, rs1, immediate=i_immediate)
    if opcode == 0x23 and funct3 in (0, 1, 2):
        offset = sign_extend(funct7 << 5 | rd, 12)
        return Instruction(("sb", "sh", "sw")[funct3], 0, rs1, rs2, offset)
    if opcode == 0x13:
        if funct3 == 1 and funct7 == 0:
            return Instruction("slli", rd, rs1, immediate=rs2)
        if funct3 == 5 and funct7 in (0x00, 0x20):
            return Instruction("srai" if funct7 else "srli", rd, rs1, immediate=rs2)
        if funct3 not in (1, 5):
            return Instruction(IMMEDIATE_OPERATIONS[funct3], rd, rs1, immediate=i_immediate)
    if opcode == 0x33:
        if funct7 == 0x00:
            return Instruction(REGISTER_OPERATIONS[funct3], rd, rs1, rs2)
        if funct7 == 0x20 and funct3 in (0, 5):
            return Instruction("sra" if funct3 else "sub", rd, rs1, rs2)
        if funct7 == 0x01:
            return Instruction(MULTIPLY_OPERATIONS[funct3], rd, rs1, rs2)
    if opcode == 0x0F and funct3 == 0:
        return Instruction("fence")
    raise IllegalInstruction(f"{word:08x}")


def decode_compressed(half):
    """Decodes an instruction of 16 bits into the 32 bit instruction that it stands for."""

    def bits(*parts):
        # Each part is (highest bit, lowest bit, position of the lowest bit in the result).
        return sum(field(half, high, low) << to for high, low, to in parts)

    def expand(name, rd=0, rs1=0, rs2=0, immediate=0):
        return Instruction(name, rd, rs1, rs2, immediate, 2)

    quadrant, funct3 = half & 3, half >> 13
    full_rd, full_rs2 = field(half, 11, 7), field(half, 6, 2)
    short_rs1, short_rs2 = 8 + field(half, 9, 7), 8 + field(half, 4, 2)
    immediate6 = sign_extend(bits((12, 12, 5), (6, 2, 0)), 6)
    shift = field(half, 6, 2)

    if quadrant == 0:
        offset = bits((12, 10, 3), (6, 6, 2), (5, 5, 6))
        if funct3 == 0:
            amount = bits((12, 11, 4), (10, 7, 6), (6, 6, 2), (5, 5, 3))
            if amount:
                return expand("addi", short_rs2, 2, immediate=amount)
        if funct3 == 2:
            return expand("lw", short_rs2, short_rs1, immediate=offset)
        if funct3 == 6:
            return expand("sw", 0, short_rs1, short_rs2, offset)

    if quadrant == 1:
        if funct3 == 0:
            return expand("addi", full_rd, full_rd, immediate=immediate6)
        if funct3 in (1, 5):
            offset = bits((12, 12, 11), (11, 11, 4), (10, 9, 8), (8, 8, 10), (7, 7, 6), (6, 6, 7),
                          (5, 3, 1), (2, 2, 5))
            return expand("jal", 1 if funct3 == 1 else 0, immediate=sign_extend(offset, 12))
        if funct3 == 2:
            return expand("addi", full_rd, 0, immediate=immediate6)
        if funct3 == 3 and full_rd == 2:
            amount = bits((12, 12, 9), (6, 6, 4), (5, 5, 6), (4, 3, 7), (2, 2, 5))
            if amount:
                return expand("addi", 2, 2, immediate=sign_extend(amount, 10))
        elif funct3 == 3 and immediate6:
            return expand("lui", full_rd, immediate=immediate6 << 12 & WORD)
        if funct3 == 4:
            kind = field(half, 11, 10)
            if kind == 2:
                return expand("andi", short_rs1, short_rs1, immediate=immediate6)
            if kind < 2 and not half >> 12 & 1:
                return expand("srai" if kind else "srli", short_rs1, short_rs1, immediate=shift)
            if kind == 3 and not half >> 12 & 1:
                name = ("sub", "xor", "or", "and")[field(half, 6, 5)]
                return expand(name, short_rs1, short_rs1, short_rs2)
        if funct3 in (6, 7):
            offset = bits((12, 12, 8), (11, 10, 3), (6, 5, 6), (4, 3, 1), (2, 2, 5))
            name = "bne" if funct3 == 7 else "beq"
            return expand(name, 0, short_rs1, 0, sign_extend(offset, 9))

    if quadrant == 2:
        if funct3 == 0 and not half >> 12 & 1:
            return expand("slli", full_rd, full_rd, immediate=shift)
        if funct3 == 2 and full_rd:
            offset = bits((12, 12, 5), (6, 4, 2), (3, 2, 6))
            return expand("lw", full_rd, 2, immediate=offset)
        if funct3 == 4:
            link = half >> 12 & 1
            if full_rs2:
                return expand("add", full_rd, full_rd if link else 0, full_rs2)
            if full_rd:
                return expand("jalr", link, full_rd)
        if funct3 == 6:
            return expand("sw", 0, 2, full_rs2, bits((12, 9, 2), (8, 7, 6)))

    raise IllegalInstruction(f"{half:04x}")


@dataclass
class Trace:
    """What one call did."""

    result: int
    path: bytes  # address of every executed instruction, in order, with the lowest bit set for a taken branch
    branches_not_taken: int
    branches_taken: int
    buffers: tuple = ()  # (address, bytes) of the filled buffers at the end


class Machine:
    """Memory and registers. Memory that was never written reads as zero."""

    def __init__(self, segments):
        self._memory = {}
        self._decoded = {}
        for address, data in segments:
            self.write(address, data)

    def write(self, address, data):
        for i, byte in enumerate(data):
            self._memory[address + i] = byte

    def read(self, address, length):
        return bytes(self._memory.get(address + i, 0) for i in range(length))

    def _fetch(self, pc):
        # Programs do not change their own code, so every address is decoded once.
        if pc not in self._decoded:
            if any(pc + i not in self._memory for i in range(2)):
                raise IllegalInstruction(f"no code at {pc:08x}")
            half = int.from_bytes(self.read(pc, 2), "little")
            if half & 3 == 3:
                self._decoded[pc] = decode(int.from_bytes(self.read(pc, 4), "little"))
            else:
                self._decoded[pc] = decode_compressed(half)
        return self._decoded[pc]

    def call(self, entry, arguments, stack, limit=1_000_000):
        """Runs a function until it returns."""
        registers = [0] * 32
        registers[1] = RETURN_ADDRESS
        registers[2] = stack
        registers[10:10 + len(arguments)] = arguments
        path = array("I")
        not_taken = taken = 0
        pc = entry
        while pc != RETURN_ADDRESS:
            if len(path) == limit:
                raise RuntimeError("the function does not return")
            path.append(pc)
            instruction = self._fetch(pc)
            name, immediate = instruction.name, instruction.immediate
            a, b = registers[instruction.rs1], registers[instruction.rs2]
            next_pc = pc + instruction.length
            value = None

            if name in ARITHMETIC:
                value = ARITHMETIC[name](a, b)
            elif name in BRANCHES:
                if BRANCHES[name](a, b):
                    taken += 1
                    path[-1] |= 1
                    next_pc = pc + immediate
                else:
                    not_taken += 1
            elif name in LOADS:
                length, is_signed = LOADS[name]
                data = self.read(a + immediate & WORD, length)
                value = int.from_bytes(data, "little", signed=is_signed)
            elif name in STORES:
                data = b.to_bytes(4, "little")[:STORES[name]]
                self.write(a + immediate & WORD, data)
            elif name in WITH_IMMEDIATE:
                value = ARITHMETIC[WITH_IMMEDIATE[name]](a, immediate & WORD)
            elif name == "lui":
                value = immediate
            elif name == "auipc":
                value = pc + immediate
            elif name == "jal":
                value, next_pc = next_pc, pc + immediate
            elif name == "jalr":
                value, next_pc = next_pc, a + immediate & ~1
            elif name != "fence":
                raise IllegalInstruction(name)

            if value is not None and instruction.rd:
                registers[instruction.rd] = value & WORD
            pc = next_pc & WORD
        return Trace(registers[10], path.tobytes(), not_taken, taken)
