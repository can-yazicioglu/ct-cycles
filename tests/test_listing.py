"""The text of the instructions on the interactive page against the disassembler of LLVM."""
import re
import unittest

from ctcycles import isa, listing, programs
from tests.test_isa import OBJDUMP, disassemble


def spelled_alike(name, operands):
    """LLVM writes numbers in base 16 and the target of a jump as an address. The page leaves the
    target out, and writes numbers in base 10, except in lui and auipc."""
    parts = [p.strip() for p in operands.split(",")] if operands else []
    if name in ("j", "jal") or name.startswith("b"):
        parts.pop()
    text = ", ".join(parts)
    if name not in ("lui", "auipc"):
        text = re.sub(r"-?0x[0-9a-f]+", lambda m: str(int(m[0], 16)), text)
    return f"{name} {text}".strip()


@unittest.skipUnless(OBJDUMP, "llvm-objdump-18 is not installed")
class ReadsLikeLlvm(unittest.TestCase):
    def test_every_program(self):
        seen = set()
        for group in ("corpus", "arms"):
            for program in programs.load_group(group)[0]:
                code = program.code[0].segments[0][1]
                for at, _, name, operands in disassemble(code):
                    word = int.from_bytes((code + bytes(4))[at:at + 4], "little")
                    text = listing.text(isa.decode(word, at), lambda address: "")
                    self.assertEqual(text, spelled_alike(name, operands))
                    seen.add(text.split()[0])
        self.assertGreater(len(seen), 30)

    def test_branches_that_compare_with_zero(self):
        """Every branch with zero on one side. Only some of them have a short name."""
        words = [0x63 | funct3 << 12 | rs1 << 15 | rs2 << 20 | 1 << 10
                 for funct3 in (0, 1, 4, 5, 6, 7) for rs1, rs2 in ((10, 0), (0, 10))]
        code = b"".join(word.to_bytes(4, "little") for word in words)
        for word, (at, _, name, operands) in zip(words, disassemble(code), strict=True):
            self.assertEqual(listing.text(isa.decode(word, at), lambda address: ""), spelled_alike(name, operands))


if __name__ == "__main__":
    unittest.main()
