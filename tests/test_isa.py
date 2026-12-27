"""The functional model against the disassembler of LLVM and against results worked out by formula."""
import itertools
import random
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from ctcycles import isa, layout, programs, trace

OBJDUMP = shutil.which("llvm-objdump-18")


def disassemble(code, *options):
    """Instructions as LLVM prints them, with addresses that count from the start of the code:
    [(address, size, name, operands)]."""
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder) / "code.bin", Path(folder) / "code.o"
        source.write_bytes(code)
        subprocess.run(["llvm-objcopy-18", "-I", "binary", "-O", "elf32-littleriscv",
                        "--rename-section", ".data=.text,code", source, target], check=True)
        text = subprocess.run([OBJDUMP, "-d", "-z", *options, "--mattr=+m,+c", target],
                              check=True, capture_output=True, text=True).stdout
    out = []
    for line in text.splitlines():
        m = re.match(r"\s*([0-9a-f]+): ((?:[0-9a-f]{2} )+)\s*(\S+)\s*(.*)", line)
        if m:
            out.append((int(m[1], 16), len(m[2].split()), m[3], m[4].split("<")[0].strip()))
    return out


def as_llvm_prints(i):
    """An instruction of the model in the notation of a full-width instruction of LLVM."""
    x, target = "x{}".format, f"{i.address + i.imm & isa.MASK:#x}"
    if i.kind == "branch":
        return i.name, [x(i.rs1), x(i.rs2), target]
    if i.kind == "load":
        return i.name, [x(i.rd), f"{i.imm:#x}({x(i.rs1)})"]
    if i.kind == "store":
        return i.name, [x(i.rs2), f"{i.imm:#x}({x(i.rs1)})"]
    if i.name == "jal":
        return i.name, [x(i.rd), target]
    if i.name == "jalr":
        return i.name, [x(i.rd), f"{i.imm:#x}({x(i.rs1)})"]
    if i.name in ("lui", "auipc"):
        return i.name, [x(i.rd), f"{i.imm >> 12:#x}"]
    if i.name in isa.OP.values():
        return i.name, [x(i.rd), x(i.rs1), x(i.rs2)]
    return i.name, [x(i.rd), x(i.rs1), f"{i.imm:#x}"]


def expand(name, operands):
    """What a compressed instruction in the notation of LLVM stands for."""
    o = [p.strip() for p in operands.split(",")] if operands else []
    if not name.startswith("c."):
        return name, o
    name = name[2:]
    if name == "nop":
        return "addi", ["x0", "x0", o[0] if o else "0x0"]
    if name == "li":
        return "addi", [o[0], "x0", o[1]]
    if name == "mv":
        return "add", [o[0], "x0", o[1]]
    if name == "lui":
        return "lui", [o[0], f"{int(o[1], 16) & 0xFFFFF:#x}"]
    if name in ("addi", "slli", "srli", "srai", "andi"):
        return name, [o[0], o[0], o[1]]
    if name in ("slli64", "srli64", "srai64"):  # a shift by zero, spelled like this by LLVM
        return name[:4], [o[0], o[0], "0x0"]
    if name == "addi16sp":
        return "addi", ["x2", "x2", o[1]]
    if name == "addi4spn":
        return "addi", o
    if name in ("add", "sub", "xor", "or", "and"):
        return name, [o[0], o[0], o[1]]
    if name in ("lw", "sw"):
        return name, o
    if name in ("lwsp", "swsp"):
        return name[:2], o
    if name in ("beqz", "bnez"):
        return name[:3], [o[0], "x0", o[1]]
    if name == "j":
        return "jal", ["x0", o[0]]
    if name == "jal":
        return "jal", ["x1", o[0]]
    if name == "jr":
        return "jalr", ["x0", f"0x0({o[0]})"]
    if name == "jalr":
        return "jalr", ["x1", f"0x0({o[0]})"]
    raise ValueError(name)


@unittest.skipUnless(OBJDUMP, "llvm-objdump-18 is not installed")
class DecoderAgreesWithLlvm(unittest.TestCase):
    def check(self, code):
        seen = 0
        for at, size, name, operands in disassemble(code, "-M", "no-aliases,numeric"):
            word = int.from_bytes((code + bytes(4))[at:at + 4], "little")
            if name == "<unknown>" or name.startswith(("c.unimp", "unimp")):
                with self.assertRaises(isa.Undecodable):
                    isa.decode(word, at)
                continue
            instruction = isa.decode(word, at)
            self.assertEqual(instruction.size, size)
            expected_name, expected = expand(name, operands)
            got_name, got = as_llvm_prints(instruction)
            self.assertEqual((got_name, got), (expected_name, expected), f"{word:08x} at {at:x}: {name} {operands}")
            seen += 1
        return seen

    def test_every_program(self):
        """The code of every measured program, with the helpers that a compiler calls, in one piece for each file.
        Every part ends with a whole instruction, so the next one begins at the right place."""
        for name, least in (("corpus", 10_000), ("assembly", 10_000)):
            code = b"".join(data for program in programs.load_programs(name) for c in program.code.values()
                            for address, data in c.segments if address < layout.DATA_BASE)
            self.assertGreater(self.check(code), least)

    def test_every_compressed_encoding(self):
        """All 49,152 half-words that are not the first half of a longer instruction."""
        known = 0
        halves = [h for h in range(1 << 16) if h & 3 != 3]
        for at in range(0, len(halves), 8192):
            part = halves[at:at + 8192]
            code = b"".join(h.to_bytes(2, "little") for h in part)
            for address, _, name, operands in disassemble(code, "-M", "no-aliases,numeric"):
                half = part[address // 2]
                try:
                    instruction = isa.decode(half, address)
                except isa.Undecodable:
                    # Encodings that RV32IMC reserves or that no program here uses.
                    reserved = (name in ("<unknown>", "c.unimp", "c.ebreak") or name.startswith("c.f")
                                or "x0" in operands.split(", ")[0] or operands.endswith("0x0")
                                or name in ("c.slli", "c.srli", "c.srai") and int(operands.split(", ")[1], 16) > 31)
                    self.assertTrue(reserved, f"{half:04x} {name} {operands}")
                    continue
                if name == "<unknown>":
                    self.fail(f"{half:04x} is unknown to LLVM, the model says {instruction}")
                self.assertEqual(as_llvm_prints(instruction), expand(name, operands), f"{half:04x}")
                known += 1
        self.assertEqual(known, 28_822)

    def test_random_full_width_encodings(self):
        """Random words with the nine opcodes that the model knows, for arithmetic with one of the upper function codes of RV32IM.
        Of these the model takes exactly those that LLVM takes."""
        generator = random.Random(1)
        opcodes = (0x37, 0x17, 0x6F, 0x67, 0x63, 0x03, 0x23, 0x13, 0x33)
        words = [generator.getrandbits(25) << 7 | generator.choice(opcodes) for _ in range(20_000)]
        # A random function code rarely means something, so arithmetic gets one that can.
        codes = {0x33: (0, 1, 32), 0x13: (0, 32)}
        words = [w & 0x1FFFFFF | generator.choice(codes[w & 0x7F]) << 25 if w & 0x7F in codes else w for w in words]
        code = b"".join(w.to_bytes(4, "little") for w in words)
        self.assertGreater(self.check(code), 12_000)


class ExecutionFollowsTheManual(unittest.TestCase):
    def test_division_by_zero_and_overflow(self):
        top, ones = 0x80000000, 0xFFFFFFFF
        results = {name: f(7, 0) & isa.MASK for name, f in isa.MULTIPLY.items() if name[0] in "dr"}
        self.assertEqual(results, {"div": ones, "divu": ones, "rem": 7, "remu": 7})
        self.assertEqual(isa.MULTIPLY["div"](top, ones) & isa.MASK, top)
        self.assertEqual(isa.MULTIPLY["rem"](top, ones) & isa.MASK, 0)

    def test_division_rounds_towards_zero(self):
        minus_seven = -7 & isa.MASK
        self.assertEqual(isa.MULTIPLY["div"](minus_seven, 2) & isa.MASK, -3 & isa.MASK)
        self.assertEqual(isa.MULTIPLY["rem"](minus_seven, 2) & isa.MASK, -1 & isa.MASK)

    def test_upper_halves_of_products(self):
        a, b = 0x80000001, 0xFFFFFFFE
        self.assertEqual(isa.MULTIPLY["mulhu"](a, b) & isa.MASK, a * b >> 32)
        self.assertEqual(isa.MULTIPLY["mulh"](a, b) & isa.MASK, ((a - (1 << 32)) * (b - (1 << 32))) >> 32 & isa.MASK)
        self.assertEqual(isa.MULTIPLY["mulhsu"](a, b) & isa.MASK, ((a - (1 << 32)) * b) >> 32 & isa.MASK)

    def test_every_program_computes_the_expected_outputs(self):
        """trace.run raises when an output is wrong."""
        listing, functions = programs.load_programs("corpus"), programs.load_functions("corpus_inputs")
        for program in listing:
            for code in program.code.values():
                trace.run_all(code, functions[program.function])

    def test_a_wrong_output_is_noticed(self):
        listing, functions = programs.load_programs("corpus"), programs.load_functions("corpus_inputs")
        function = functions["ct_add128"]
        case = function.inputs[0]
        address, data = case.want[0]
        spoiled = case._replace(want=((address, bytes([data[0] ^ 1]) + data[1:]),) + case.want[1:])
        code = next(p for p in listing if p.function == "ct_add128").code[0]
        with self.assertRaisesRegex(trace.WrongOutput, "buffer"):
            trace.run(code, function, spoiled)
        function = functions["ct_sel_and_or"]
        case = function.inputs[0]
        code = next(p for p in listing if p.function == "ct_sel_and_or").code[0]
        with self.assertRaisesRegex(trace.WrongOutput, "result"):
            trace.run(code, function, case._replace(result=case.result ^ 1))

    def test_loads_of_half_words(self):
        """No stored program has them."""
        # sh a0,0(a1)   lh a3,0(a1)   lhu a4,0(a1)   ret
        code = b"".join(w.to_bytes(4, "little") for w in (0x00A59023, 0x00059683, 0x0005D703, 0x00008067))
        machine = isa.Machine([(layout.CODE_BASE, code)])
        machine.call(layout.CODE_BASE, (0x1234FFFE, layout.BUFFER_BASE), 0x00100FF0)
        self.assertEqual((machine.registers[13], machine.registers[14]), (0xFFFFFFFE, 0xFFFE))


class SecretsAreFollowed(unittest.TestCase):
    def test_from_every_secret_argument_and_buffer(self):
        """A branch on one of four arguments, or on a word from one of four buffers, is marked if that one holds a secret."""
        places = tuple(layout.BUFFER_BASE + n * layout.BUFFER_STEP for n in range(4))
        # beqz aN, 1f   1: ret      and      lw a3, 0(aN)   beqz a3, 1f   1: ret
        arguments = [beqz + "8280" for beqz in ("09c1", "89c1", "09c2", "89c2")], (1, 2, 3, 4), ()
        buffers = [lw + "89c2" "8280" for lw in ("1441", "9441", "1442", "9442")], places, tuple((at, b"1234") for at in places)
        choices = [marked for n in (1, 2, 3, 4) for marked in itertools.combinations(range(4), n)]
        for codes, values, fill in (arguments, buffers):
            case = programs.Input("own", values, fill, (), None)
            for position, text in enumerate(codes):
                code = programs.Code(layout.CODE_BASE, ((layout.CODE_BASE, bytes.fromhex(text)),))
                for marked in choices:
                    function = programs.Function("own", () if fill else marked, marked if fill else (), (case,))
                    branches = [s for s in trace.run(code, function, case).steps if s.instruction.kind == "branch"]
                    self.assertEqual([b.secret for b in branches], [position in marked], (text, marked))

    def run_words(self, words, secret_registers=(10,), memory=()):
        code = b"".join(w.to_bytes(4, "little") for w in words)
        machine = isa.Machine([(layout.CODE_BASE, code), *memory])
        for r in secret_registers:
            machine.secret_registers[r] = True
        return machine, machine.call(layout.CODE_BASE, (1, layout.BUFFER_BASE, 0), 0x00100FF0)

    def test_through_registers_and_memory(self):
        # sw a0,0(a1)   lw a3,0(a1)   beq a3,x0,+4   ret
        _, steps = self.run_words([0x00A5A023, 0x0005A683, 0x00068263, 0x00008067])
        self.assertEqual([s.secret for s in steps], [False, False, True, False])

    def test_a_public_value_overwrites_a_secret_one(self):
        # sw a0,0(a1)   sw x0,0(a1)   lw a3,0(a1)   beq a3,x0,+4   ret
        _, steps = self.run_words([0x00A5A023, 0x0005A023, 0x0005A683, 0x00068263, 0x00008067])
        self.assertFalse(any(s.secret for s in steps))

    def test_a_value_read_at_a_secret_address(self):
        # slli a0,a0,2   add a1,a1,a0   lw a3,0(a1)   beq a3,x0,+4   ret
        _, steps = self.run_words([0x00251513, 0x00A585B3, 0x0005A683, 0x00068263, 0x00008067])
        self.assertEqual([s.secret for s in steps], [True, True, True, True, False])

    def test_a_public_value_written_at_a_secret_address(self):
        # slli a0,a0,2   add a4,a1,a0   sw x0,0(a4)   lw a3,4(a1)   beq a3,x0,+4   ret
        _, steps = self.run_words([0x00251513, 0x00A58733, 0x00072023, 0x0045A683, 0x00068263, 0x00008067])
        self.assertEqual([s.secret for s in steps], [True, True, True, False, True, False])

    def test_byte_by_byte(self):
        # sb a0,0(a1)   lbu a3,1(a1)   beq a3,x0,+4   lbu a3,0(a1)   beq a3,x0,+4   lw a3,0(a1)   beq a3,x0,+4   ret
        _, steps = self.run_words([0x00A58023, 0x0015C683, 0x00068263, 0x0005C683, 0x00068263, 0x0005A683, 0x00068263, 0x00008067])
        self.assertEqual([s.secret for s in steps if s.instruction.kind == "branch"], [False, True, True])
        # sw a0,0(a1)   sb x0,1(a1)   lbu a3,1(a1)   beq a3,x0,+4   lbu a3,2(a1)   beq a3,x0,+4   ret
        _, steps = self.run_words([0x00A5A023, 0x000580A3, 0x0015C683, 0x00068263, 0x0025C683, 0x00068263, 0x00008067])
        self.assertEqual([s.secret for s in steps if s.instruction.kind == "branch"], [False, True])
        # sb a0,3(a1)   lw a3,0(a1)   beq a3,x0,+4   ret
        _, steps = self.run_words([0x00A581A3, 0x0005A683, 0x00068263, 0x00008067])
        self.assertEqual([s.secret for s in steps], [False, False, True, False])

    def test_through_the_second_operand(self):
        # beq x0,a0,+4   add a3,x0,a0   beq x0,a3,+4   ret
        _, steps = self.run_words([0x00A00263, 0x00A006B3, 0x00D00263, 0x00008067])
        self.assertEqual([s.secret for s in steps], [True, True, True, False])

    def test_not_through_a_branch(self):
        """The bit follows the data. A branch on a secret is itself what the search is for."""
        # addi a3,x0,1   beq a0,x0,+8   addi a3,x0,2   beq a3,x0,+4   ret
        _, steps = self.run_words([0x00100693, 0x00050463, 0x00200693, 0x00068263, 0x00008067])
        self.assertEqual([s.secret for s in steps], [False, True, False, False, False])


if __name__ == "__main__":
    unittest.main()
