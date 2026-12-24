"""The rule and its version for slower memory, on paths of a few instructions and on the measured tables."""
import itertools
import shutil
import sys
import unittest
from collections import Counter

from ctcycles import assembly, bench, cores, fetch, isa, measure, pairs, predict, programs, report, rule

sys.path.insert(0, str(programs.ROOT / "tools"))

ON, OFF = rule.COSTS["ibex-opentitan", "on"], rule.COSTS["ibex-opentitan", "off"]


def path(*instructions):
    """Steps from (size, name, taken) triples, laid out one after the other from address 0."""
    steps, address = [], 0
    for size, name, taken in instructions:
        step = isa.Instruction(address, size, name, 0, 0, 0, 0)
        address += size
        steps.append(isa.Step(step, address, taken, False))
    return steps


class OnePath(unittest.TestCase):
    def test_a_branch_that_falls_through_pays_with_the_mode_on(self):
        steps = path((2, "beq", False), (2, "addi", False), (2, "jalr", False))
        self.assertEqual(rule.predict(steps, OFF), 3 + 1 + 1 + 2)
        self.assertEqual(rule.predict(steps, ON), 3 + 3 + 1 + 2)

    def test_a_wide_instruction_across_two_words_costs_a_cycle_where_the_core_fetches_anew(self):
        steps = path((2, "beq", False), (4, "addi", False), (2, "jalr", False))
        self.assertEqual(rule.predict(steps, OFF), 3 + 1 + 1 + 2)
        self.assertEqual(rule.predict(steps, ON), 3 + 3 + 1 + 1 + 2)

    def test_the_change_is_the_difference_of_two_predictions(self):
        for steps in (path((2, "beq", False), (4, "addi", False), (2, "jalr", False)),
                      path((4, "bne", True), (2, "beq", False), (2, "jalr", False))):
            self.assertEqual(rule.change(steps, OFF, ON), rule.predict(steps, ON) - rule.predict(steps, OFF))

    def test_a_jump_to_a_register_waits_one_cycle_longer_on_cv32e40s(self):
        load = isa.Instruction(0, 2, "lw", 1, 2, 0, 12)
        for between, late in ((0, 2), (1, 1), (2, 0)):
            others = [isa.Instruction(2 + 2 * n, 2, "addi", 2, 2, 0, 16) for n in range(between)]
            back = isa.Instruction(2 + 2 * between, 2, "jalr", 0, 1, 0, 0)
            steps = [isa.Step(i, i.end, False, False) for i in (load, *others, back)]
            self.assertEqual(rule.predict(steps, rule.COSTS["cv32e40s-unhardened-pc", "off"]), 3 + 1 + between + late + 2)
            self.assertEqual(rule.predict(steps, OFF), 3 + 1 + between + max(late - 1, 0) + 2)

    def test_a_wait_can_disappear_in_the_longer_branch(self):
        """`change` leaves this case out. docs/rule.md names it, and tests/test_bench.py measures it."""
        load, back = isa.Instruction(0, 2, "lw", 1, 2, 0, 12), isa.Instruction(4, 2, "jalr", 0, 1, 0, 0)
        steps = [isa.Step(i, i.end, False, False) for i in (load, isa.Instruction(2, 2, "beq", 0, 8, 0, 4), back)]
        for target, disappears in (("ibex-opentitan", 0), ("cv32e40s", 0), ("cv32e40s-unhardened-pc", 1)):
            off, on = rule.COSTS[target, "off"], rule.COSTS[target, "on"]
            self.assertEqual(rule.predict(steps, on) - rule.predict(steps, off), rule.change(steps, off, on) - disappears)

    def test_an_instruction_without_a_fixed_cost_is_refused(self):
        with self.assertRaises(rule.NoFixedCost):
            rule.predict(path((4, "divu", False), (2, "jalr", False)), OFF)


class AsAFormula(unittest.TestCase):
    """The difference between two paths with equally many branches is w - k*m with the mode off and w + c with it on, see
    docs/rule.md. Compared with the measured differences."""

    @staticmethod
    def branches(path):
        """Every executed branch with the instruction after it."""
        following = [s.instruction for s in path.steps[1:]]
        return [(s.taken, i) for s, i in zip(path.steps, following) if s.instruction.kind == "branch"]

    def rest(self, path, costs):
        """What the path takes without the cost of its branches."""
        return rule.predict(path.steps, costs) - sum(costs.taken if taken else costs.untaken for taken, _ in self.branches(path))

    def wide_after(self, path):
        return sum(not taken and rule.crosses_a_word(following) for taken, following in self.branches(path))

    def test_it_gives_every_two_paths_of_every_code_that_branches_on_a_secret(self):
        parts = Counter()
        for target in ("ibex-opentitan", "cv32e40s", "cv32e40s-unhardened-pc"):
            costs = rule.COSTS[target, "off"]
            k = costs.taken - costs.untaken
            for cell in report.branching(0) + report.branching(2):
                off, on = (report.counts("corpus", target, cell, mode, 0) for mode in ("off", "on"))
                of_path = {path.number: (pairs.not_taken(path), self.rest(path, costs), self.wide_after(path))
                           for path in cell.paths}
                compared = tuple(path.number for path in pairs.pair_of(cell))
                for first, other in itertools.permutations(of_path, 2):
                    m, w, c = (a - b for a, b in zip(of_path[first], of_path[other]))
                    if m < 0:
                        continue  # the same two paths the other way round
                    found = [off[first] - off[other], on[first] - on[other]]
                    self.assertEqual(found, [w - k * m, w + c], (target, cell.program.name, cell.start, first, other))
                    if m:  # the mode never makes the first path faster, and in the main setting always slower
                        least = 1 if (target, cell.start) == (report.MAIN, 0) else 0
                        self.assertGreaterEqual(c + k * m, least, (target, cell.program.name, cell.start, first, other))
                    if (target, cell.start, first, other) == (report.MAIN, 0, *compared):
                        parts[report.word(*found), w, m, c] += 1
        self.assertEqual({key: n for key, n in parts.items() if key[0] in ("exposed", "hidden")},
                         {("exposed", 1, 1, 0): 7, ("exposed", 4, 4, 0): 7, ("hidden", 0, 1, 0): 3})

    def test_branch_and_skipped_instruction_in_the_other_exposed_codes(self):
        """The numbers of the README, for every executed branch on the secret."""
        codes = [cell for cell, word, _ in report.main_words() if word == "exposed"
                 and all(len(skipped) == 1 for skipped in report.skipped_by_secret_branches(cell).values())]
        self.assertEqual(len(codes), 13)
        for mode, expected in (("off", {True: 2, False: 2}), ("on", {True: 3, False: 4})):
            costs = rule.COSTS[report.MAIN, mode]
            for steps in (path.steps for cell in codes for path in cell.paths):
                for branch, second, third in zip(steps, steps[1:], steps[2:]):
                    if branch.instruction.kind == "branch" and branch.secret:
                        cycles = rule.cost(branch, second.instruction, costs)
                        if not branch.taken:
                            cycles += rule.cost(second, third.instruction, costs)
                        self.assertEqual(cycles, expected[branch.taken])

    def test_the_exposed_code_whose_branches_skip_more_than_one_instruction(self):
        cell = next(c for c in report.branching(0) if c.program.name == "ct_cmovznz_u64.clang15-O2")
        skipped = [[i.name for i in instructions] for instructions in report.skipped_by_secret_branches(cell).values()]
        self.assertEqual(skipped, [["add"]] + 3 * [["addi", "jal"]])
        _, jumps = pairs.pair_of(cell)
        self.assertEqual([rule.crosses_a_word(following) for _, following in self.branches(jumps)], [False, True, True, True])
        for mode, cycles in (("off", (4, 4)), ("on", (6, 5))):
            costs = rule.COSTS[report.MAIN, mode]
            self.assertEqual((costs.untaken + costs.alu + costs.jump, costs.taken + 1 + costs.alu), cycles)


@unittest.skipUnless(shutil.which("clang-18"), "clang-18 is not installed")
class FreshPrograms(unittest.TestCase):
    def test_both_rules_predict_random_programs_of_another_seed(self):
        import fresh_programs
        import make_assembly
        entries = assembly.random_programs(seed=2, count=5)
        cells = measure.cells_from(make_assembly.group_of_programs("random", entries), assembly.functions())
        for target in ("ibex-opentitan", "hazard3-parameters"):
            for name, (counts, wrong) in fresh_programs.compare(cells, target, workers=2).items():
                self.assertGreater(counts, 0)
                self.assertEqual(wrong, 0, (target, name))


class Tables(unittest.TestCase):
    """The last two use the committed tables in results/."""

    def test_the_rule_and_the_replay_agree_when_memory_answers_at_once(self):
        guests = bench.load_guests()
        for group in ("sweep", "corpus"):
            for cell in measure.cells_of(group):
                for (target, _), costs in rule.COSTS.items():
                    if target == "hazard3-default":
                        continue  # its branch predictor is known to the replay only
                    guest = guests[cores.MODELS[cores.TARGETS[target].model].guest]
                    for p in cell.paths:
                        replayed = fetch.predict(target, costs, 0, p, cell.program.code[cell.start], guest)
                        self.assertEqual(replayed, rule.predict(p.steps, costs), (target, cell.program.name))

    def test_every_miss_is_one_of_the_known_ones(self):
        known = {(t, "control.misaligned-load") for t in cores.TARGETS}
        for line in predict.OUTPUT.read_text().splitlines()[1:]:
            name, _, target, _, _, predicted, missed, which = line.split("\t")
            self.assertGreater(int(predicted), 0)
            if name == "costs" and target == "hazard3-default":
                continue  # a branch predictor makes the past count
            if missed != "0":
                self.assertIn((target, which), known)

    def test_switching_the_mode_on_changes_a_difference_by_what_the_rule_says(self):
        for target in ("ibex-opentitan", "cv32e40s", "cv32e40s-unhardened-pc"):
            measured = measure.load("corpus", target)
            for cell in measure.cells_of("corpus"):
                pair = pairs.pair_of(cell)
                if not pair:
                    continue

                def difference(mode):
                    first, second = (measured[cell.program.name, cell.start, p.number][mode, 0][0] for p in pair)
                    return first - second

                costs = rule.COSTS[target, "off"], rule.COSTS[target, "on"]
                expected = rule.change(pair[0].steps, *costs) - rule.change(pair[1].steps, *costs)
                self.assertEqual(difference("on") - difference("off"), expected)


if __name__ == "__main__":
    unittest.main()
