"""The words for a pair of differences, and a second way to count them."""
import json
import unittest
from collections import Counter

from ctcycles import measure, report


def rows(name):
    lines = (measure.RESULTS / name).read_text().splitlines()
    head = lines[0].split("\t")
    return [dict(zip(head, line.split("\t"))) for line in lines[1:]]


class Words(unittest.TestCase):
    def test_each_word(self):
        for off, on, expected in ((0, 0, "none"), (0, 4, "exposed"), (0, -1, "exposed"), (-1, 0, "hidden"),
                                  (-3, 4, "turned"), (3, -4, "turned"), (8, 12, "larger"), (-1, -2, "larger"),
                                  (5, 2, "smaller"), (-5, -2, "smaller"), (3, 3, "same")):
            self.assertEqual(report.word(off, on), expected, (off, on))


class Summary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = json.loads((measure.RESULTS / "summary.json").read_text())
        cls.differences = rows("differences.tsv")

    def test_the_main_result_counted_from_the_table(self):
        chosen = [r for r in self.differences
                  if r["target"] == "ibex-opentitan" and r["wait"] == "0" and r["start"] == "0"]
        words = Counter(r["word"] for r in chosen)
        main = self.summary["main result"]
        self.assertEqual({k: v for k, v in main.items() if k in words}, dict(words))
        self.assertEqual(main["codes"], len({r["program"] for r in chosen}))
        self.assertEqual(main["differ off"], words["hidden"] + words["turned"] + words["larger"])
        self.assertEqual(main["differ on"], words["exposed"] + words["turned"] + words["larger"])

    def test_the_two_compared_paths_differ_exactly_when_any_two_paths_do(self):
        """For memory that answers at once, so the pairs of pairs.py do not miss a difference."""
        by_setting = Counter()
        for r in self.differences:
            if r["wait"] == "0" and r["call"] == "any":
                for mode in ("off", "on"):
                    by_setting[r["target"], mode] += r[mode] != "0"
        for r in rows("verdicts.tsv"):
            if r["wait"] == "0" and r["call"] == "any" and (r["target"], r["mode"]) in by_setting:
                self.assertEqual(int(r["path and cycles"]), by_setting[r["target"], r["mode"]])

    def test_without_a_branch_on_a_secret_no_count_depends_on_it(self):
        self.assertEqual({r["only cycles"] for r in rows("verdicts.tsv")}, {"0"})

    def test_ibex_and_cv32e40s_give_the_same_differences(self):
        """Where a taken branch costs one cycle more on both: CV32E40S with PC hardening."""
        def of(target):
            return {(r["program"], r["start"]): (r["off"], r["on"]) for r in self.differences
                    if r["target"] == target and r["wait"] == "0"}
        self.assertEqual(of("ibex-opentitan"), of("cv32e40s"))
        self.assertNotEqual(of("ibex-opentitan"), of("cv32e40s-unhardened-pc"))


if __name__ == "__main__":
    unittest.main()
