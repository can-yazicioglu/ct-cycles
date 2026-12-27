"""The second test bench has to notice when something is wrong, too. A core that plays a script takes the place of the real one."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SECOND = HERE.parent / "crosscheck"
sys.path.insert(0, str(SECOND))
import paths  # noqa: E402
import run  # noqa: E402
from cores import IBEX, Core  # noqa: E402
from programs import BUFFER, Cell, Input  # noqa: E402

# The addresses that start.S writes to.
START, STOP, MODE, PREPARE, RESULT, DONE, TRAP = (0x240000 + 4 * n for n in range(7))
ON = IBEX.mode_values["on"]
FUNCTION = Cell(program="scripted", start=0, function="scripted", entry=0x100000, segments=((0x100000, b"\x82\x80"),), inputs=(
    Input(name="i0", arguments=(0, 0, 0, 0), fill=(), want=((BUFFER, b"\x2a\0\0\0"),), result=7),))


def call(*more, stored=0x2a, result=7):
    """One word for each cycle of a call. It takes two cycles, and one more for each further word."""
    return [(PREPARE, 0), (START, 0), (BUFFER, stored), *more, (STOP, 0), (RESULT, result)]


class SecondBench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        folder = Path(cls.folder.name)
        (folder / "start.bin").write_bytes(bytes(4))
        sources = SECOND / "sim/bench.cc", SECOND / "sim/jobs.cc", HERE / "scripted_core.cc"
        subprocess.run(["g++", "-std=c++17", "-I", SECOND / "sim", *sources, "-o", folder / "simulator"], check=True)

    def measure(self, *words, mode=ON):
        script = " ".join(word if isinstance(word, str) else "{:x}={:x}".format(*word) for word in [(MODE, mode), *words])
        with (mock.patch.object(Core, "folder", Path(self.folder.name)), mock.patch.dict(os.environ, SCRIPT=script)):
            return run.measure(run.Setting(IBEX, "on"), FUNCTION)

    def test_without_a_fault_it_counts(self):
        self.assertEqual(self.measure(*call(), *call(), (DONE, 0)), [2])
        self.assertEqual(self.measure(*call("wait"), *call("wait"), (DONE, 0)), [3])

    def test_these_faults_end_the_run(self):
        good, end = call(), (DONE, 0)
        for reason, words in {
                "wrong result": (*good, *call(result=8), end),
                "wrong memory content": (*good, *call(stored=0x2b), end),
                "exception with cause 2": (*good, *call((TRAP, 2)), end),
                "a call is missing": (*good, end),
                "alarm: alert": (*good, *call("alert"), end),
                "the core went to sleep": (*good, *call("sleep"), end),
                "no end within the cycle limit": (*good, *good),
                "first call 2, second call 3": (*good, *call("wait"), end)}.items():
            with self.subTest(reason), self.assertRaisesRegex(RuntimeError, reason):
                self.measure(*words)
        with self.assertRaisesRegex(RuntimeError, "the mode register reads back as 0"):
            self.measure(*good, *good, end, mode=0)

    def test_two_times_for_one_path_are_noticed(self):
        case, traces = FUNCTION.inputs[0], [mock.Mock(path="one"), mock.Mock(path="one")]
        two = replace(FUNCTION, inputs=(case, replace(case, name="i1")))
        paths.check_counts(two, traces, [2, 2])
        with self.assertRaisesRegex(RuntimeError, "i1: same path, different count"):
            paths.check_counts(two, traces, [2, 3])


class Parts(unittest.TestCase):
    """Every fifth program is compared with its own lines. The tables stand in for the simulators here."""

    def test_a_change_shows_in_one_part(self):
        counts, doubled = {}, None
        for name in (*run.COUNTS.values(), "counts_memory.tsv"):
            head, *lines = (line.split("\t") for line in (SECOND / "results" / name).read_text().splitlines())
            counts |= {(program, int(start), item, setting): int(count) for program, start, item, *row in lines
                       for setting, count in zip(head[3:], row, strict=True)}

        def measure(setting, cell):
            factor = 2 if (str(setting), cell.program, cell.start) == doubled else 1
            return [factor * counts[cell.program, cell.start, item.name, str(setting)] for item in cell.inputs]

        def different(part):
            """The tables that a part finds different."""
            with (mock.patch.object(run, "measure", measure), contextlib.redirect_stdout(io.StringIO()) as output,
                  mock.patch.object(sys, "argv", ["run.py", "--check", "--part", part])):
                self.assertEqual(run.main(), "DIFFERENT" in output.getvalue())
            return [line.split(":")[0] for line in output.getvalue().splitlines() if line.endswith("DIFFERENT")]

        parts = [f"{number}/5" for number in range(1, 6)]
        self.assertEqual([different(part) for part in ("1/1", *parts)], [[]] * 6)
        for name, setting in {"counts.tsv": "ibex-opentitan.on", "counts_memory.tsv": "ibex-opentitan.off.cache"}.items():
            doubled = setting, "ct_cmovznz_u64.clang15-O1", 2
            self.assertEqual(sorted(different(part) for part in parts), [[], [], [], [], [name, "verdicts.tsv"]])


if __name__ == "__main__":
    unittest.main()
