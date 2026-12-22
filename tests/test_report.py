"""The words for a pair of differences, and a second way to count them."""
import json
import unittest
from collections import Counter

from ctcycles import assembly, cores, measure, report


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
        words, both = Counter(r["word"] for r in chosen), 0
        for word in ("turned", "larger", "smaller", "same"):
            both += words.pop(word, 0)
        self.assertEqual(self.summary["main result"], {
            "codes": len({r["program"] for r in chosen}), "both": both, **words,
            "differ off": words["hidden"] + both, "differ on": words["exposed"] + both})

    def test_the_exposed_codes_grouped_by_branches_end_at_the_differences_of_the_table(self):
        ends = Counter(int(r["on"]) for r in self.differences if r["word"] == "exposed"
                       and (r["target"], r["wait"], r["start"]) == ("ibex-opentitan", "0", "0"))
        groups = self.summary["exposed codes by executed branches on the secret"].values()
        self.assertEqual({on: group["codes"] for group in groups for on in group["differences"]}, dict(ends))

    def test_the_main_result_in_builds_matches_the_table_of_repairs(self):
        words = self.summary["main result in builds and functions"]
        plain = [r for r in rows("repairs.tsv") if r["variant"] == "plain" and r["start"] == "0"]
        def builds(*names):
            return sum(words[name]["builds"] for name in names)
        self.assertEqual(builds("hidden", "turned", "larger"), sum(r["differs off"] == "1" for r in plain))
        self.assertEqual(builds("exposed", "turned", "larger"), sum(r["differs on"] == "1" for r in plain))
        self.assertEqual(builds(*words), len(plain))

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

    def test_the_time_depends_on_the_secret_if_any_two_secrets_differ(self):
        """The two compared paths are not enough once there is a cache. Counted here from the table of
        verdicts, in every setting that has a mode."""
        for r in rows("verdicts.tsv"):
            if r["target"] in report.WITH_MODE:
                call = -1 if r["call"] == "any" else int(r["call"]) - 1
                found = sum(report.differs("corpus", r["target"], cell, r["mode"], int(r["wait"]), call)
                            for cell in report.cells("corpus"))
                self.assertEqual(found, int(r["path and cycles"]), (r["target"], r["mode"], r["wait"], r["call"]))

    def test_without_a_branch_on_a_secret_no_count_depends_on_it(self):
        self.assertEqual({r["only cycles"] for r in rows("verdicts.tsv")}, {"0"})

    def test_ibex_and_cv32e40s_give_the_same_differences(self):
        """Where a taken branch costs one cycle more on both: CV32E40S with PC hardening."""
        def of(target):
            return {(r["program"], r["start"]): (r["off"], r["on"]) for r in self.differences
                    if r["target"] == target and r["wait"] == "0"}
        self.assertEqual(of("ibex-opentitan"), of("cv32e40s"))
        self.assertNotEqual(of("ibex-opentitan"), of("cv32e40s-unhardened-pc"))


class Instructions(unittest.TestCase):
    def test_every_instruction_of_zkt_has_one_count(self):
        """Except mulh and mulhsu on Hazard3 without its fast multiplier, as its manual says."""
        summary = json.loads((measure.RESULTS / "summary.json").read_text())
        tried = {cell.program.name.removeprefix("operand.") for cell in report.cells("operand")}
        self.assertLessEqual(set(assembly.ZKT), tried)
        for target, found in summary["instructions with more than one count"].items():
            expected = {"mulh", "mulhsu"} if target.startswith("hazard3-parameters") else set()
            self.assertEqual(set(found) & set(assembly.ZKT), expected, target)


class EqualArms(unittest.TestCase):
    """Two arms with the same instructions, read straight from the tables. No cache."""

    def test_the_mode_hides_the_branch_if_the_arms_begin_at_the_same_alignment(self):
        for target in ("ibex-opentitan", "cv32e40s", "cv32e40s-unhardened-pc"):
            table = {(r["program"], r["path"]): r for r in rows(f"arms/{target}.tsv")}
            unequal = 0
            for (program, path), row in table.items():
                if path == "1":
                    continue
                other = table[program, "1"]
                first, second = (int(at) % 4 for at in program.split(".")[2:])
                for wait in measure.WAITS:
                    if first == second:
                        self.assertEqual(row[f"on.{wait}"], other[f"on.{wait}"], (target, program, wait))
                        self.assertNotEqual(row[f"off.{wait}"], other[f"off.{wait}"], (target, program, wait))
                    else:
                        unequal += row[f"on.{wait}"] != other[f"on.{wait}"]
            self.assertGreater(unequal, 0, target)


class SameDifferences(unittest.TestCase):
    """Statements in docs/settings.md about settings that give the same differences."""

    @staticmethod
    def of(target, mode, wait, call=-1):
        return {(c.program.name, c.start): report.difference("corpus", target, c, mode, wait, call)
                for c in report.cells("corpus") if len(c.paths) > 1}

    def test_hazard3_without_its_predictor_and_ibex_opentitan_with_the_mode_off(self):
        for wait in measure.WAITS:
            self.assertEqual(self.of("hazard3-parameters", "none", wait), self.of("ibex-opentitan", "off", wait))

    def test_with_the_mode_on_all_settings_with_a_mode_agree_at_full_speed(self):
        main = self.of("ibex-opentitan", "on", 0)
        self.assertEqual(self.of("cv32e40s", "on", 0), main)
        self.assertEqual(self.of("cv32e40s-unhardened-pc", "on", 0), main)

    def test_three_codes_never_differ_in_total_without_cache_and_predictor(self):
        quiet = set(self.of("ibex-small", "none", 0))
        for target, settings in cores.TARGETS.items():
            if settings.remembers:
                continue
            for mode in settings.modes:
                for wait in measure.WAITS:
                    for cell in report.cells("corpus"):
                        if len(set(report.counts("corpus", target, cell, mode, wait, -1))) > 1:
                            quiet.discard((cell.program.name, cell.start))
        self.assertEqual(quiet, {(f"ct_table_scan.clang15-{level}", 0) for level in ("O1", "Os", "Oz")})


if __name__ == "__main__":
    unittest.main()
