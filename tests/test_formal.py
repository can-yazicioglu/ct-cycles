"""The answers of the solver, and its counterexamples replayed in the simulated core."""
import json
import unittest

from ctcycles import bench, measure, programs, trace


def counts_of(name, pairs):
    """The cycles of a call with one instruction, for pairs of operands, on the core with the sequential circuit."""
    listing, functions = programs.load_group("operand")
    program = next(p for p in listing if p.name == f"operand.{name}")
    function = functions["operands"]._replace(inputs=tuple(
        programs.Input(f"pair{n}", tuple(int(x, 16) for x in pair), (), (), None) for n, pair in enumerate(pairs)))
    runs = trace.run_all(program.code[0], function)
    inputs = tuple(r.input._replace(result=r.result, want=r.buffers) for r in runs)
    core = "hazard3-parameters"
    return [o.calls[-1].cycles for o in bench.run(core, "none", 0, [(program, 0, bench.repeat(inputs, core))])]


class Answers(unittest.TestCase):
    def setUp(self):
        self.answers = json.loads((measure.RESULTS / "formal.json").read_text())

    def test_unsigned_multiplication_always_takes_the_same_time(self):
        for unroll in (1, 2):
            self.assertEqual(self.answers[f"always, {unroll} bit per cycle"], "PASS")
            self.assertEqual(self.answers[f"reached, {unroll} bit per cycle"], "PASS")

    def test_the_operands_of_the_solver_differ_in_simulation_too(self):
        for name in ("mulh", "mulhsu"):
            self.assertEqual(self.answers[f"one {name}"], "FAIL")
            pairs = self.answers[f"operands of {name}"]
            first, second = counts_of(name, pairs)
            self.assertNotEqual(first, second)
            for unsigned in ("mul", "mulhu"):
                self.assertEqual(len(set(counts_of(unsigned, pairs))), 1)


if __name__ == "__main__":
    unittest.main()
