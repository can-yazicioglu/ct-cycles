"""The stored short programs are what their sources give. For those of the corpus, tools/make_corpus.py checks it."""
import re
import shutil
import subprocess
import sys
import unittest

from ctcycles import programs

sys.path.insert(0, str(programs.ROOT / "tools"))
import make_assembly  # noqa: E402
import make_guest  # noqa: E402


@unittest.skipUnless(shutil.which("clang-18") and shutil.which("ld.lld-18"), "clang-18 or lld-18 is not installed")
class Stored(unittest.TestCase):
    def test_the_start_program(self):
        self.assertTrue((programs.FOLDER / "guest.json").read_text() == make_guest.assembled(), "python3 tools/make_guest.py")

    def test_the_short_programs(self):
        _, text = make_assembly.assembled()
        self.assertTrue((programs.FOLDER / "assembly.json").read_text() == text, "python3 tools/make_assembly.py")


@unittest.skipUnless(shutil.which("clang-18"), "clang-18 is not installed")
class WiderThanARegister(unittest.TestCase):
    """The rule for firmware in docs/repairs.md. The corpus has the comparison."""
    LEVELS = "-O1", "-O2", "-O3", "-Os", "-Oz"

    def branches_and_calls(self, source, level):
        assembly = subprocess.run(["clang-18", "--target=riscv32-unknown-elf", "-march=rv32imc", "-mabi=ilp32", level, "-S",
                                   "-x", "c", "-", "-o", "-"], input=source, check=True, capture_output=True, text=True).stdout
        return re.findall(r"^\t(b\w+)\t", assembly, re.M) + re.findall(r"^\tcall\t(\w+)", assembly, re.M)

    def test_a_shift_by_a_secret_amount(self):
        """At -Oz clang calls a function of a run-time library instead."""
        for shift, function in ("x >> n", "__lshrdi3"), ("x << n", "__ashldi3"):
            source = f"unsigned long long shifted(unsigned long long x, unsigned n) {{ return {shift}; }}"
            for level in self.LEVELS:
                self.assertEqual(self.branches_and_calls(source, level), [function] if level == "-Oz" else ["bltz"], (shift, level))

    def test_an_addition_or_subtraction_of_numbers_wider_than_two_registers(self):
        for bits, operator, branches in ((128, "+", 1), (128, "-", 1), (96, "+", 1), (96, "-", 1), (64, "+", 0), (64, "-", 0)):
            wide = f"unsigned _BitInt({bits})"
            for level in self.LEVELS:
                found = self.branches_and_calls(f"{wide} result({wide} a, {wide} b) {{ return a {operator} b; }}", level)
                self.assertEqual(len(found), branches, (bits, operator, level, found))

    def test_an_addition_of_128_bits_with_32_bit_numbers_only(self):
        word = "sum = x[{0}] + y[{0}]; lost = sum < y[{0}]; x[{0}] = sum + carry; carry = lost | (x[{0}] < carry);"
        source = f"""void add(unsigned *x, const unsigned *y) {{
            unsigned sum, lost, carry = 0; {" ".join(word.format(k) for k in range(4))} }}"""
        for level in self.LEVELS:
            self.assertEqual(self.branches_and_calls(source, level), [], level)


if __name__ == "__main__":
    unittest.main()
