"""The answers of the proof about two copies of a core, and its induction on a circuit of two registers."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from ctcycles import measure, programs

sys.path.insert(0, str(programs.ROOT / "formal/cores"))
try:
    import prove
except ImportError:  # the packages of requirements.txt are missing
    prove = None


class Answers(unittest.TestCase):
    def setUp(self):
        self.found = json.loads((measure.RESULTS / "cores.json").read_text())

    def test_with_the_mode_on_no_difference_is_possible(self):
        proved = {name: numbers for name, numbers in self.found.items() if "a difference is possible" in numbers}
        settings = ("", "-cache", "-dummies", "-cache-and-dummies")
        self.assertEqual(set(proved), {"cv32e40s", *(f"ibex-opentitan{on}" for on in settings)})
        for name, numbers in proved.items():
            self.assertFalse(numbers["a difference is possible"], name)
            self.assertFalse(numbers["the mode can be off"], name)
            self.assertTrue(numbers["a branch can go both ways"], name)
            self.assertTrue(numbers.get("two divisions can do different steps", not name.startswith("cv32e40s")), name)
            self.assertEqual(numbers["random runs"]["runs with a difference"], 0, name)
            self.assertGreater(numbers["random runs"]["branches that went both ways"], 20000, name)

    def test_the_random_runs_find_every_difference_that_is_known(self):
        for name in ("ibex-opentitan-mode-off", "cv32e40s-mode-off", "ibex-without-branch-target-unit"):
            self.assertGreater(self.found[name]["random runs"]["runs with a difference"], 10000, name)


def number(value):
    """A number in the format AIGER: seven bits in each byte, the lowest ones first."""
    out = bytearray()
    while value > 127:
        out.append(value & 127 | 128)
        value >>= 7
    return bytes(out + bytes([value]))


@unittest.skipUnless(prove, "the packages of requirements.txt are not installed")
class Induction(unittest.TestCase):
    """The first register changes in every cycle. The second one becomes 1 after the first was 1 and the input is 1. So they are
    never 1 together, and each of them can be 1. The third one keeps its value. All begin with 0."""

    def setUp(self):
        change, first, second, third, gate = 2, 4, 6, 8, 10  # literals: twice the number of a signal, plus 1 for its opposite
        text = (f"aig 5 1 3 1 1\n{first ^ 1} 0\n{gate} 0\n{third} 0\n0\n").encode()
        text += number(gate - first) + number(first - change) + b"l0 first\nl1 second\nl2 third\no0 never\n"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "small.aig")
            path.write_bytes(text)
            self.circuit = prove.Circuit(path)
        self.together = (first ^ 1, second ^ 1)
        self.alone = [(first ^ 1,), (second ^ 1,)]
        self.third = third

    def test_only_what_holds_in_every_state_is_kept(self):
        kept, *_ = prove.induction(self.circuit, [*self.alone, self.together], [], "never")
        self.assertEqual(kept, [self.together])

    def test_a_statement_that_does_not_hold_at_first_is_dropped(self):
        """If the third register were 1 it would stay so."""
        kept, *_ = prove.induction(self.circuit, [(self.third,), (self.third ^ 1,)], [], "never")
        self.assertEqual(kept, [(self.third ^ 1,)])


if __name__ == "__main__":
    unittest.main()
