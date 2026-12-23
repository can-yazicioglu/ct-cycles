"""The bench has to notice when something is wrong, and a sample has to give the committed counts."""
import unittest

from ctcycles import assembly, bench, cores, layout, measure, programs

TARGET = "hazard3-parameters"  # the smallest model


def cell(group, name, start=0):
    return next(c for c in measure.cells_of(group) if c.program.name == name and c.start == start)


def run(c, inputs, target=TARGET, mode="none", **options):
    return bench.run(target, mode, 0, [(c.program, c.start, bench.repeat(inputs, target))], **options)


class Alarms(unittest.TestCase):
    def test_a_wrong_result_ends_the_run(self):
        c = cell("corpus", "ct_sel_and_or.clang15-O1")
        case = c.function.inputs[0]
        with self.assertRaisesRegex(bench.BenchFailed, "wrong result"):
            run(c, (case._replace(result=case.result ^ 1),))

    def test_a_wrong_buffer_ends_the_run(self):
        c = cell("corpus", "ct_add128.clang17-O1")
        case = c.function.inputs[0]
        address, data = case.want[0]
        with self.assertRaisesRegex(bench.BenchFailed, "wrong buffer"):
            run(c, (case._replace(want=((address, bytes([data[0] ^ 1]) + data[1:]),)),))

    def test_a_trap_ends_the_run(self):
        """Hazard3 shows an illegal instruction at its trace port, CV32E40S only by jumping to the trap handler."""
        c = cell("cost", "cost.empty")
        entry = c.program.code[0].entry
        broken = c.program._replace(code={0: programs.Code(entry, ((entry, bytes(4)),))})  # an illegal instruction
        for target, mode, reason in ((TARGET, "none", "the core raised an alert"), ("cv32e40s", "off", "FAILED: trap")):
            with self.subTest(target=target), self.assertRaisesRegex(bench.BenchFailed, reason):
                bench.run(target, mode, 0, [(broken, 0, bench.repeat(c.function.inputs, target))])

    def test_a_core_that_does_not_take_the_mode_is_noticed(self):
        """Ibex small has no timing mode, so the bit reads back as zero."""
        c = cell("cost", "cost.empty")
        small = cores.TARGETS["ibex-small"]
        cores.TARGETS["ibex-small, asked for the mode"] = small._replace(modes={"on": 0b10})
        try:
            with self.assertRaisesRegex(bench.BenchFailed, "the core reports mode 0, not 2"):
                run(c, c.function.inputs, "ibex-small, asked for the mode", "on")
        finally:
            del cores.TARGETS["ibex-small, asked for the mode"]

    def test_two_calls_that_take_different_times_are_noticed(self):
        """The function leaves a word below the stack pointer. The next call finds it there, and its branch to the next
        instruction, so to the same path, goes the other way."""
        code = bytes.fromhex("032601ff"   # lw   a2, -16(sp)
                             "8546"       # li   a3, 1
                             "2328d1fe"   # sw   a3, -16(sp)
                             "09c2"       # beqz a2, 1f
                             "8280")      # 1: ret
        entry = layout.CODE_BASE
        program = cell("control", "control.branch-free").program._replace(
            name="control.leaves-a-word", size=len(code), code={0: programs.Code(entry, ((entry, code),))})
        with self.assertRaisesRegex(measure.WrongPath, "the last two calls take 10 and 9 cycles"):
            measure.measure(measure.cells_from([program], assembly.functions()), TARGET, (0,), 1)

    def test_a_path_that_the_model_does_not_know_is_noticed(self):
        c = cell("control", "control.branch-free")
        paths = tuple(p._replace(steps=p.steps[:-1]) for p in c.paths)
        with self.assertRaises(measure.WrongPath):
            measure.counts([c._replace(paths=paths)], run(c, c.function.inputs), remembers=False)

    def test_two_times_for_one_path_are_noticed(self):
        """With the mode off Ibex divides by zero in fewer cycles than by one, on the same path."""
        c = cell("control", "control.divide")
        divisors = [i for i in c.function.inputs if i.arguments in ((0, 1), (1, 1))]
        by_path = measure.counts([c], run(c, divisors, "ibex-opentitan", "off"), remembers=False)
        with self.assertRaisesRegex(measure.WrongPath, "took 7,42 cycles"):
            measure.refuse_two_times(by_path)


class Sample(unittest.TestCase):
    """One small program of every kind, on every target, in every mode, at every memory speed."""
    PROGRAMS = (("corpus", "ct_sel_and_or.clang15-O1"), ("corpus", "ct_add128.clang17-O1"),
                ("barrier", "ct_sel_and_or+asm_barrier.clang15-O1"), ("control", "control.divide"))

    def compare(self, waits, seed):
        for target, settings in cores.TARGETS.items():
            for group, name in self.PROGRAMS:
                if not measure.is_measured(group, target):
                    continue
                c = cell(group, name)
                table = measure.load(group, target)
                for mode in settings.modes:
                    for wait in waits:
                        outcomes = bench.run(target, mode, wait, [(c.program, 0, measure.runs_of(c, target))], seed)
                        found = measure.counts([c], outcomes, settings.remembers)
                        for (program, start, path), values in found.items():
                            self.assertEqual(sorted(values), table[program, start, path][mode, wait],
                                             (target, mode, wait, name))

    def test_the_committed_counts_come_back(self):
        self.compare(measure.WAITS, seed=0)

    def test_the_state_before_the_reset_does_not_matter(self):
        """Every register starts at a random value instead of zero."""
        self.compare((0,), seed=1)
        self.compare((0,), seed=2)


if __name__ == "__main__":
    unittest.main()
