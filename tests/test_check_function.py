"""tools/check_function.py on machine code whose counts are known, and on a C file."""
import random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from ctcycles import layout, measure, programs

sys.path.insert(0, str(programs.ROOT / "tools"))
import check_function  # noqa: E402


def stored(name):
    return next(p for p in programs.load_group("corpus")[0] if p.name == name)


def cell(name, calls, secret):
    program = stored(name)
    return check_function.cell_of(program.function, program.code[0], check_function.function_of(program.function, calls, secret))


def listed(found):
    return check_function.depending_on_a_secret(found.program.code[0], found.function)


class KnownCode(unittest.TestCase):
    def test_a_select_that_became_a_branch(self):
        found = cell("ct_sel_and_or.clang18-O1", ["0,5,9", "1,5,9", "1,5,9"], [0])
        (instruction, directions), = listed(found)
        self.assertEqual((instruction.name, directions), ("beq", Counter({True: 1, False: 2})))
        off, on = check_function.cycles(found, "ibex-opentitan")
        self.assertEqual((off, on), ([9, 9, 9], [10, 11, 11]))
        self.assertIn("exposes", check_function.verdict(off, on))

    def test_pointers_and_the_counts_of_the_corpus(self):
        """The time depends on the path and not on the data, so other numbers give the counts in results/."""
        name, numbers = "ct_cmovznz_u64.clang18-Os", ",".join("@" + bytes(range(n, n + 32)).hex() for n in (1, 50, 99))
        found = cell(name, [f"0,{numbers}", f"7,{numbers}"], [0])
        known = measure.load("corpus", "ibex-opentitan")
        for mode, counts in zip(("off", "on"), check_function.cycles(found, "ibex-opentitan")):
            table = {known[name, 0, path][mode, 0][0] for path in (0, 1)}
            self.assertEqual(set(counts), table, mode)

    def test_a_secret_behind_a_pointer(self):
        """The branch is on the lowest bit of a byte. With 2 and 4 there it goes the same way, and the marks still find it."""
        for values in ((0, 1), (2, 4)):
            found = cell("ct_ghash_halve.clang15-O1", [f"@{'00' * 8}{b:02x}{'00' * 7},@{'00' * 16}" for b in values], [0])
            names = [(branch.name, len(directions)) for branch, directions in listed(found)]
            self.assertEqual(names, [("beq", 2 if values == (0, 1) else 1)])

    def test_calls_that_make_no_sense_are_refused(self):
        for calls, secret, reason in (
                ("0,5 1,6", 0, "secret arguments only"), ("0,5 1", 0, "the same number of arguments"),
                ("0 1", 1, "position of an argument"), ("0 0x0", 0, "different secrets"),
                ("@11 @2211", 0, "the same number of bytes"), ("0 @11", 0, "a number in every call"),
                ("0 0x100000000", 0, "takes two arguments"), ("0 09", 0, "neither a number"),
                ("@1 @2", 0, "pairs of digits"), ("@00x12289 @01", 0, "at most 12288 bytes"),
                ("0,1,2,3,4 1,1,2,3,4", 0, "at most 4")):
            with self.assertRaisesRegex(SystemExit, reason):
                check_function.function_of("f", calls.split(" "), [secret])

    def test_a_function_that_uses_more_bytes_than_the_call_gives_is_refused(self):
        """Behind them it would find the bytes of another pointer, which can be the secret."""
        name, bits = "ct_cmovznz_u64.clang18-Os", ["0", "7"]
        for first, reason in (("@00x32", None), ("@00x24", "loads 4 bytes at offset 24 behind pointer number 1"),
                              ("5", "at 0x5. No call gives it such an address")):
            found = check_function.function_of(name, [f"{bit},{first},@{'01' * 32},@{'02' * 32}" for bit in bits], [0])
            if reason:
                with self.assertRaisesRegex(SystemExit, reason):
                    check_function.depending_on_a_secret(stored(name).code[0], found)
            else:
                self.assertTrue(check_function.depending_on_a_secret(stored(name).code[0], found))

    def test_a_place_in_front_of_every_name(self):
        self.assertEqual(check_function.place_of(layout.CODE_BASE + 6, "own", {}), "code+0x6")

    def test_a_function_that_remembers_its_last_call_is_refused(self):
        # lui a1, 0x120   lw a2, 0(a1)   sw a0, 0(a1)   mv a0, a2   ret
        code = bytes.fromhex("b7051200" "03a60500" "23a0a500" "3285" "8280")
        memory = (layout.CODE_BASE, code), (layout.DATA_BASE, bytes(4))
        calls = check_function.function_of("last", ["5", "6"], [0])
        found = check_function.cell_of("last", programs.Code(layout.CODE_BASE, memory), calls)
        with self.assertRaisesRegex(SystemExit, "keeps something from one call to the next"):
            check_function.cycles(found, "ibex-opentitan")


@unittest.skipUnless(shutil.which("clang-18") and shutil.which("ld.lld-18"), "clang-18 and lld-18 are not installed")
class FromC(unittest.TestCase):
    @staticmethod
    def answer(source, *words):
        """What the command says about a function of a C file."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "own.c"
            path.write_text(source)
            return subprocess.run([sys.executable, programs.ROOT / "tools/check_function.py", path, *words],
                                  capture_output=True, text=True)

    def test_a_maximum_with_a_mask(self):
        source = "unsigned ct_max(unsigned a, unsigned b)\n{ unsigned m = -(unsigned)(a < b); return (b & m) | (a & ~m); }\n"
        done = self.answer(source, "ct_max", "--secret", "0", "--secret", "1", "--call", "1,2", "--call", "2,1", "--", "-O2")
        self.assertIn("bltu a1, a0", done.stdout)
        self.assertIn("In these calls the mode exposes the secret.", done.stdout)

    def test_a_number_that_a_branch_has_chosen(self):
        """The division by it depends on the secret, too, and stands behind another function in the file."""
        source = ("unsigned first(unsigned a) { return a + 1; }\n"
                  "unsigned divide(unsigned s, unsigned a, unsigned b)\n"
                  "{ unsigned m = -(s & 1); return 1000000u / ((a & m) | (b & ~m)); }\n")
        for start in ("0", "2"):
            done = self.answer(source, "divide", "--secret", "0", "--call", "0,5,9", "--call", "1,5,9",
                               "--start", start, "--", "-Os")
            self.assertRegex(done.stdout, r"beqz .*branch, taken 1 and not taken 1 times\n.*divu .*division\n")

    def test_a_file_that_cannot_be_compiled_or_linked_gets_an_answer_without_a_trace(self):
        for source, answer in (
                ("unsigned own(unsigned a) { return a +; }\n", "clang-18 could not compile"),
                ("unsigned other(unsigned);\nunsigned own(unsigned a) { return other(a); }\n", "without a library"),
                ("unsigned other(unsigned a) { return a; }\n", "has no function own"),
                ("const volatile char t[70000] = {1};\nunsigned own(unsigned a) { return t[a]; }\n", "more than 64 KB")):
            done = self.answer(source, "own", "--secret", "0", "--call", "1", "--call", "2")
            self.assertIn(answer, done.stderr)
            self.assertNotIn("Traceback", done.stderr)

    def test_an_object_file(self):
        """The same answer as for the C file from which it was made."""
        source, calls = programs.ROOT / "examples/select.c", ["--secret", "0", "--call", "0,5,9", "--call", "1,5,9"]
        with tempfile.TemporaryDirectory() as folder:
            made = Path(folder) / "select.o"
            subprocess.run(["clang-18", "--target=riscv32-unknown-elf", "-march=rv32imc", "-mabi=ilp32", "-O2",
                            "-c", source, "-o", made], check=True)
            tool = [sys.executable, programs.ROOT / "tools/check_function.py"]
            answers = [subprocess.run([*tool, file, "select_word", *calls, "--", "-O2"], capture_output=True, text=True,
                                      check=True).stdout for file in (source, made)]
        self.assertIn("In these calls the mode exposes the secret.", answers[0])
        self.assertEqual(*answers)

    def test_a_function_in_a_section_of_its_own(self):
        """As firmware does it for code that runs from the RAM."""
        source = "__attribute__((section(\".ram.code\"))) unsigned own(unsigned s, unsigned a) { return s & 1 ? a * 3 : a; }\n"
        for start in ("0", "2"):
            done = self.answer(source, "own", "--secret", "0", "--call", "0,5", "--call", "1,5", "--start", start, "--", "-Os")
            self.assertRegex(done.stdout, r"Cycles of a call(.*\n)+.* 0,5\n.* 1,5\n")

    @staticmethod
    def examples():
        """The commands in docs/your-function.md and what each of them prints."""
        blocks = re.findall(r"```\n(.*?)```", (programs.ROOT / "docs/your-function.md").read_text(), re.S)
        return list(zip(blocks[::2], blocks[1::2], strict=True))

    def test_the_example_of_the_page(self):
        """The command in docs/your-function.md prints what stands there, and a barrier on the mask helps."""
        command, answer = self.examples()[0]
        arguments = [sys.executable, *shlex.split(command.replace("\\\n", ""))[1:]]
        plain, repaired = (subprocess.run([*arguments, *more], cwd=programs.ROOT, capture_output=True, text=True, check=True)
                           for more in ((), ("-DBARRIER",)))
        self.assertIn(answer, plain.stdout)
        self.assertIn("No branch, address or division depends on a secret", repaired.stdout)
        self.assertEqual(re.findall(r"^  (\d+) +(\d+) ", repaired.stdout, re.M), [("11", "11")] * 2)

    def test_in_a_loop_the_time_counts_the_bits(self):
        """The second example of the page, and the same with 200 random words."""
        command, answer = self.examples()[1]
        done = subprocess.run([sys.executable, *shlex.split(command.replace("\\\n", ""))[1:]], cwd=programs.ROOT,
                              capture_output=True, text=True, check=True)
        self.assertIn(answer, done.stdout)
        words = [0, *(random.Random(1).getrandbits(32) for _ in range(200))]
        code, _ = check_function.link(programs.ROOT / "examples/loop.c", "sum_of_chosen", ["-Os"])
        found = check_function.cell_of("sum_of_chosen", code, check_function.function_of(
            "sum_of_chosen", [f"{word},5,9" for word in words], [0]))
        off, on = check_function.cycles(found, "ibex-opentitan")
        self.assertEqual((set(off), on), ({296}, [361 + word.bit_count() for word in words]))


if __name__ == "__main__":
    unittest.main()
