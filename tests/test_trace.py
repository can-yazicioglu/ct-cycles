"""What the functional model says about paths and secrets."""
import itertools
import unittest
from collections import defaultdict

from ctcycles import assembly, layout, measure, pairs, programs, trace
from ctcycles.isa import Machine


def secret_steps(cell, *kinds):
    return [s for p in cell.paths for s in p.steps if s.secret and s.instruction.kind in kinds]


def arms(cell):
    """For code without calls: what runs between each branch on a secret and the place where its two ways meet again, as the
    names of the instructions. For every such branch two sets: what was seen after it fell through, and what after it was
    taken. If only one way was ever seen, its set holds an empty arm and the other set nothing."""
    following = defaultdict(set)
    for step in (step for path in cell.paths for step in path.steps):
        assert step.instruction.kind != "jump" or not step.instruction.rd, "a call"
        following[step.instruction.address].add(step.next)
    passed = {address: {*following, trace.RETURN_ADDRESS} for address in following}  # by every way from there to the end
    passed[trace.RETURN_ADDRESS] = {trace.RETURN_ADDRESS}
    before = None
    while passed != before:
        before = dict(passed)
        for address, after in following.items():
            passed[address] = {address}.union(set.intersection(*(passed[n] for n in after)))
    out = {}
    for path in cell.paths:
        for n, step in enumerate(path.steps):
            if step.secret and step.instruction.kind == "branch":
                address = step.instruction.address
                meet = max(passed[address] - {address}, key=lambda other: len(passed[other]))
                arm = itertools.takewhile(lambda s: s.instruction.address != meet, path.steps[n + 1:])
                out.setdefault(address, (set(), set()))[step.taken].add(tuple(s.instruction.name for s in arm))
    return list(out.values())


class Secrets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cells = measure.cells_of("corpus")
        cls.repaired = measure.cells_of("barrier") + measure.cells_of("repair")

    def test_a_path_depends_on_the_secret_exactly_where_a_branch_does(self):
        for cell in self.cells + self.repaired:
            self.assertEqual(len(cell.paths) > 1, bool(secret_steps(cell, "branch")), cell.program.name)

    def test_the_branch_of_a_loop_is_not_called_secret(self):
        cell = next(c for c in self.cells if c.program.name == "ct_table_scan.clang15-O1")
        branches = [s for s in cell.paths[0].steps if s.instruction.kind == "branch"]
        self.assertEqual({s.secret for s in branches}, {True, False})

    def test_no_address_is_computed_from_a_secret(self):
        for cell in self.cells + self.repaired:
            self.assertEqual(secret_steps(cell, "load", "store"), [], cell.program.name)

    def test_the_corpus_does_not_multiply_or_divide(self):
        """So there only branches can make the time depend on a secret."""
        for cell in self.cells:
            kinds = {s.instruction.kind for p in cell.paths for s in p.steps}
            self.assertLessEqual(kinds, {"alu", "load", "store", "branch", "jump"}, cell.program.name)

    def test_with_a_barrier_one_function_multiplies_by_the_secret(self):
        for cell in self.repaired:
            self.assertEqual(bool(secret_steps(cell, "mul")), cell.program.function == "ct_ghash_halve", cell.program.name)

    def test_no_code_has_two_equal_arms(self):
        """Behind no branch on a secret that was seen to go both ways do both arms hold the same instructions in the same
        order, even if only their names are compared. The programs made for this do have such arms."""
        for cell in self.cells + self.repaired:
            for falls_through, taken in arms(cell):
                self.assertEqual(falls_through & taken, set(), cell.program.name)
        for cell in measure.cells_of("arms"):
            ((falls_through, taken),) = arms(cell)
            self.assertEqual((len(taken), falls_through), (1, taken), cell.program.name)

    def test_equal_arms_in_a_loop_are_found(self):
        code = bytes.fromhex("8d47"   # li   a5, 3
                             "13771500" "0581"  # 1: andi a4, a0, 1; srli a0, a0, 1
                             "19c3"   # beqz a4, 2f
                             "0506" "19a0"      # addi a2, a2, 1; j 3f
                             "0506" "09a0"      # 2: addi a2, a2, 1; j 3f
                             "fd17" "fdf7"      # 3: addi a5, a5, -1; bnez a5, 1b
                             "8280")  # ret
        program = programs.Program("loop", "decision", "control", (), (), len(code), {
            0: programs.Code(layout.CODE_BASE, ((layout.CODE_BASE, code),))})
        cell, = measure.cells_from([program], assembly.functions())
        self.assertEqual(len(cell.paths), 2)
        self.assertEqual(arms(cell), [({("addi", "jal")}, {("addi", "jal")})])

    def test_a_branch_on_a_secret_can_choose_an_address(self):
        """The compiler turns the choice between two words into one between two pointers. Then the
        same load reads from one buffer or from the other. Without a branch no address changes."""
        for cell in self.cells:
            by_path = {}
            for r in trace.run_all(cell.program.code[cell.start], cell.function):
                by_path.setdefault(r.path, set()).add(tuple(s.data for s in r.steps if s.data is not None))
            self.assertEqual({len(found) for found in by_path.values()}, {1}, cell.program.name)
        cell = next(c for c in self.cells if c.program.name == "ct_cmovznz_u64.clang18-Os")
        read = [{s.data & ~0xFF for s in p.steps if s.instruction.kind == "load"} for p in cell.paths]
        self.assertEqual(sorted(map(len, read)), [1, 1])
        self.assertNotEqual(*read)

    def test_every_branch_on_a_secret_was_seen_in_both_directions(self):
        """Random inputs miss rare directions, see extra_inputs.py. In one program 14 branches can go only one way. Each of them
        is fixed by another branch, the one before it. There all 16 secrets were run."""
        for cell in self.cells + self.repaired:
            seen, before = {}, {}
            for path in cell.paths:
                last = None
                for step in path.steps:
                    if step.instruction.kind == "branch" and step.secret:
                        seen.setdefault(step.instruction.address, set()).add(step.taken)
                        before.setdefault(step.instruction.address, set()).add(last)
                        last = step.instruction.address, step.taken
            one_way = [a for a, directions in seen.items() if len(directions) == 1]
            if cell.program.name == "ct_table_scan.clang15-O2":
                self.assertEqual(len(one_way), 14)
                self.assertEqual([len(before[a]) for a in one_way], [1] * 14)
                self.assertEqual(len({min(before[a]) for a in one_way}), 14)
                self.assertEqual({i.arguments[1] for i in cell.function.inputs}, set(range(16)))
            else:
                self.assertEqual(one_way, [], cell.program.name)

    def test_random_inputs_never_take_the_rare_direction(self):
        """Of the inputs of constant-time-mcu for ct_add128 only all zeros and all ones do. Without
        such inputs the function would look clean."""
        cell = next(c for c in self.cells if c.program.name == "ct_add128.clang17-O1")
        rare = min(cell.paths, key=lambda p: len(p.inputs))
        self.assertEqual([name for name in rare.inputs if name.startswith("i")], ["i0", "i1"])
        for buffer in range(2):
            values = [next(i for i in cell.function.inputs if i.name == name).fill[buffer][1] for name in ("i0", "i1")]
            self.assertEqual(values, [bytes(16), b"\xff" * 16])


class Registers(unittest.TestCase):
    def test_no_program_uses_a_register_that_nothing_has_set(self):
        """`hazard3-parameters` keeps what a register held before the reset, so an output or a time could depend on it. The mark
        of a secret, put on every register that a call does not set, shows that none does. Saving one and restoring it does not
        count as a use."""
        given = {0, 1, 2, 10, 11, 12, 13}  # zero, ra, sp and a0 to a3
        for cell in itertools.chain(*map(measure.cells_of, programs.GROUPS)):
            code, inputs = cell.program.code[cell.start], {case.name: case for case in cell.function.inputs}
            for path in cell.paths:
                case = inputs[path.inputs[0]]
                machine = Machine(code.segments + case.fill)
                machine.secret_registers = [n not in given for n in range(32)]
                steps = machine.call(code.entry, case.arguments, trace.RETURN_ADDRESS)
                buffers = {address + n for address, data in case.fill for n in range(len(data))}
                self.assertFalse(any(s.secret for s in steps) or machine.secret_registers[10] or machine.secret_bytes & buffers,
                                 cell.program.name)


class Pairs(unittest.TestCase):
    def test_the_path_of_frommsg_bits_depends_on_the_top_bits_of_four_bytes(self):
        found = 0
        for cell in measure.cells_of("corpus"):
            if cell.program.function == "ct_frommsg_bits" and len(cell.paths) > 1:
                message = {i.name: i.fill[1][1] for i in cell.function.inputs}
                patterns = [{tuple(byte >> 7 for byte in message[name]) for name in p.inputs} for p in cell.paths]
                self.assertTrue(all(len(p) == 1 for p in patterns), cell.program.name)
                self.assertEqual(len(set.union(*patterns)), len(patterns), cell.program.name)
                found += 1
        self.assertGreater(found, 0)

    def test_all_paths_of_a_code_execute_the_same_number_of_branches(self):
        for cell in measure.cells_of("corpus"):
            branches = {sum(s.instruction.kind == "branch" for s in p.steps) for p in cell.paths}
            self.assertEqual(len(branches), 1, cell.program.name)

    def test_branches_on_nothing_secret_go_the_same_way_on_every_path(self):
        """So the number of branches that fall through differs only by those on the secret."""
        for cell in measure.cells_of("corpus") + measure.cells_of("barrier") + measure.cells_of("repair"):
            others = {tuple((s.instruction.address, s.taken) for s in p.steps
                            if s.instruction.kind == "branch" and not s.secret) for p in cell.paths}
            self.assertEqual(len(others), 1, cell.program.name)

    def test_the_first_path_of_a_pair_does_not_jump_more_often(self):
        """Counted from the addresses alone: a branch falls through if the instruction right behind it comes next."""
        def falls_through(path):
            following = [s.instruction.address for s in path.steps[1:]]
            return sum(s.instruction.kind == "branch" and s.instruction.end == after for s, after in zip(path.steps, following))
        for cell in measure.cells_of("corpus"):
            pair = pairs.pair_of(cell)
            if pair:
                self.assertGreaterEqual(falls_through(pair.falls_through), falls_through(pair.jumps), cell.program.name)

    def test_two_paths_that_fall_through_equally_often_are_refused(self):
        cell = next(c for c in measure.cells_of("corpus") if c.program.function == "ct_add128")
        with self.assertRaisesRegex(ValueError, "do not tell which"):
            pairs.pair_of(cell._replace(paths=(cell.paths[0], cell.paths[0]._replace(number=1))))

    def test_two_extreme_secrets_with_one_path_are_refused(self):
        cell = next(c for c in measure.cells_of("corpus") if c.program.function == "ct_table_scan" and len(c.paths) > 1)
        one, other = cell.paths[:2]
        everything = one._replace(inputs=tuple(i.name for i in cell.function.inputs))
        with self.assertRaisesRegex(ValueError, "no two paths"):
            pairs.pair_of(cell._replace(paths=(everything, other._replace(inputs=()))))


if __name__ == "__main__":
    unittest.main()
