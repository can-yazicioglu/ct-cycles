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
    def test_a_shift_by_a_secret_amount_becomes_a_branch(self):
        """The rule for firmware in docs/repairs.md. At -Oz clang calls a function of its runtime library instead."""
        for shift in ("x >> n", "x << n"):
            source = f"unsigned long long shifted(unsigned long long x, unsigned n) {{ return {shift}; }}"
            for level in ("-O1", "-O2", "-O3", "-Os"):
                assembly = subprocess.run(["clang-18", "--target=riscv32-unknown-elf", "-march=rv32imc", "-mabi=ilp32", level,
                                           "-S", "-x", "c", "-", "-o", "-"], input=source, check=True, capture_output=True,
                                          text=True).stdout
                self.assertEqual(re.findall(r"^\t(b\w+)\t", assembly, re.M), ["bltz"], (shift, level))


if __name__ == "__main__":
    unittest.main()
