"""The mode together with random dummy instructions."""
import csv
import unittest

from ctcycles import dummies, measure, pairs, report


def rows():
    with open(dummies.TABLE, newline="") as table:
        return {row["program"]: row for row in csv.DictReader(table, delimiter="\t")}


class Table(unittest.TestCase):
    def test_the_mean_differs_where_one_path_executes_more_instructions(self):
        """The other codes of the corpus stay within three standard errors of zero."""
        table = rows()
        for cell in report.branching(0):
            row = table[cell.program.name]
            self.assertEqual(int(row["on"]), report.difference("corpus", dummies.TARGET, cell, "on", 0), cell.program.name)
            for mask in dummies.MASKS:
                mean, error = (float(row[f"{mask:03b}.{column}"]) for column in ("mean", "error"))
                if int(row["more"]):
                    self.assertGreater(mean, 4 * error, (cell.program.name, mask))
                else:
                    self.assertLess(abs(mean), 3 * error, (cell.program.name, mask))

    def test_the_path_on_which_more_branches_fall_through_never_executes_fewer_instructions(self):
        table = rows()
        self.assertEqual(list(table), [cell.program.name for cell in dummies.cells()])
        for cell in dummies.cells():
            pair = pairs.pair_of(cell)
            more = len(pair.falls_through.steps) - len(pair.jumps.steps)
            self.assertGreaterEqual(more, 0, cell.program.name)
            self.assertEqual(more, int(table[cell.program.name]["more"]), cell.program.name)

    def test_guesses(self):
        """Times that only one path takes give it away, and the same times on both paths tell nothing."""
        self.assertEqual(dummies.right_guesses([10] * 8, [11] * 8), 100)
        self.assertEqual(dummies.right_guesses([10, 11] * 4, [10, 11] * 4), 50)
        self.assertEqual(dummies.right_guesses([10, 10, 10, 11], [11, 11, 11, 11]), 87.5)


class Sample(unittest.TestCase):
    def test_the_first_seeds_give_the_committed_sums(self):
        for cell in (*dummies.cells()[::8], dummies.cells()[-1]):
            for mask in dummies.MASKS:
                times = list(zip(*dummies.with_dummies(cell, mask, dummies.SAMPLE)))
                self.assertEqual(sum(first - second for first, second in times),
                                 int(rows()[cell.program.name][f"{mask:03b}.first{dummies.SAMPLE}"]), (cell.program.name, mask))
                self.assertGreater(len(set(times)), 1)  # another seed can give another time

    def test_two_arms_with_the_same_instructions_at_the_same_place_in_a_word_take_the_same_time_with_every_seed(self):
        cells = []
        for cell in measure.cells_of("arms"):
            _, _, first, second, *_ = cell.program.name.split(".")
            if (int(first) - int(second)) % 4 == 0:
                cells.append(cell)
        for cell in cells[::11]:  # there are twelve for each kind of arm, so this takes every kind and every place
            for mask in dummies.MASKS:
                first, second = dummies.with_dummies(cell, mask, 10)
                self.assertEqual(first, second, (cell.program.name, mask))
                self.assertGreater(len(set(first)), 1)


if __name__ == "__main__":
    unittest.main()
