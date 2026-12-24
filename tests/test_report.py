"""The words for a pair of differences, and a second way to count them."""
import itertools
import json
import unittest
from collections import Counter

from ctcycles import assembly, cores, measure, pairs, report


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
            if r["wait"] == "0":
                for mode in ("off", "on"):
                    by_setting[r["target"], mode] += r[mode] != "0"
        for r in rows("verdicts.tsv"):
            if r["wait"] == "0" and (r["target"], r["mode"]) in by_setting:
                self.assertEqual(int(r["path and cycles"]), by_setting[r["target"], r["mode"]])

    def test_the_time_depends_on_the_secret_if_any_two_secrets_differ(self):
        """The two compared paths are not enough for the core with a branch predictor."""
        for r in rows("verdicts.tsv"):
            found = sum(report.differs("corpus", r["target"], cell, r["mode"], int(r["wait"]))
                        for cell in report.cells("corpus"))
            self.assertEqual(found, int(r["path and cycles"]), (r["target"], r["mode"], r["wait"]))

    def test_in_the_corpus_no_count_depends_on_a_secret_without_a_branch_on_it(self):
        self.assertEqual({r["only cycles"] for r in rows("verdicts.tsv")}, {"0"})

    def test_ibex_and_cv32e40s_give_the_same_differences(self):
        """While memory answers at once, and where a taken branch costs one cycle more on both: CV32E40S with PC hardening."""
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
    """Two arms with the same instructions, read straight from the tables."""

    TARGETS = ("ibex-opentitan", "cv32e40s", "cv32e40s-unhardened-pc")

    def pairs(self, target):
        """The name of each program, where its arms begin, and the counts of its two paths."""
        table = {(r["program"], r["path"]): r for r in rows(f"arms/{target}.tsv")}
        for program in dict.fromkeys(name for name, _ in table):
            first, second, *alike = program.split(".")[2:]
            yield program, int(first) - int(second), bool(alike), table[program, "0"], table[program, "1"]

    def test_the_same_address_modulo_4_is_enough_if_memory_answers_at_once(self):
        for target in self.TARGETS:
            others = 0
            for program, distance, _, a, b in self.pairs(target):
                if distance % 4 == 0:
                    self.assertEqual(a["on.0"], b["on.0"], (target, program))
                else:
                    others += a["on.0"] != b["on.0"]
            self.assertGreater(others, 0, target)

    def test_with_slower_memory_the_same_address_modulo_4_is_not_enough(self):
        """The same address modulo 8 is, if the same words stand after both arms, too."""
        for target in self.TARGETS:
            others = 0
            for program, distance, alike, a, b in self.pairs(target):
                for wait in measure.WAITS[1:]:
                    if alike:
                        self.assertEqual(a[f"on.{wait}"], b[f"on.{wait}"], (target, program, wait))
                    elif distance % 4 == 0:
                        others += a[f"on.{wait}"] != b[f"on.{wait}"]
            self.assertGreater(others, 0, target)

    def test_with_the_mode_off_arms_at_the_same_address_modulo_4_always_differ(self):
        for target in self.TARGETS:
            for program, distance, _, a, b in self.pairs(target):
                for wait in measure.WAITS:
                    if distance % 4 == 0:
                        self.assertNotEqual(a[f"off.{wait}"], b[f"off.{wait}"], (target, program, wait))


class OneWay(unittest.TestCase):
    """The corpus in the 22 settings of docs/settings.md: the mode never makes the path on which more branches fall through faster,
    compared with the other one."""

    def test_no_difference_goes_down(self):
        """At 0 modulo 4 the mode raises it in every setting, except in three codes, where it stays at zero. At 2 modulo 4 two of
        these are different on Ibex opentitan with the cache off and one extra cycle per fetch, one by one. There the mode raises
        it to zero. One difference of another code stays where it is."""
        still, others, stays = Counter(), {}, []
        for row in rows("differences.tsv"):
            off, on = int(row["off"]), int(row["on"])
            self.assertGreaterEqual(on, off, row)
            still[row["program"], row["start"]] += on == off == 0
            if on == off != 0:
                stays.append((row["program"], row["start"], row["target"], row["wait"]))
            if row["program"] in ("ct_table_scan.clang15-Os", "ct_table_scan.clang15-Oz") and on != off:
                others[row["program"], row["start"], row["target"], row["wait"]] = (off, on)
        name, every = "ct_table_scan.clang15-{}".format, len(report.MEASURED)
        self.assertEqual({key: settings for key, settings in still.items() if settings}, {
            **{(name(level), "0"): every for level in ("O1", "Os", "Oz")}, (name("O1"), "2"): every,
            (name("Os"), "2"): every - 2, (name("Oz"), "2"): every - 2})
        self.assertEqual(stays, [("ct_cmovznz_u64.clang18-Os", "2", "cv32e40s", "1")])
        self.assertEqual(others, {(name(level), "2", target, "1"): (-2, 0) for level in ("Os", "Oz")
                                  for target in ("ibex-opentitan", "ibex-opentitan-slow-data")})

    def test_a_line_stays_at_zero_exactly_where_all_paths_have_the_same_instructions_in_another_order(self):
        level = {row["program"] for row in rows("differences.tsv")
                 if (row["target"], row["wait"], row["start"], row["off"], row["on"]) == (report.MAIN, "0", "0", "0", "0")}

        def kinds(path):
            return frozenset(Counter((s.instruction.name, s.instruction.size) for s in path.steps).items())

        for what in (kinds, pairs.not_taken):
            self.assertEqual(level, {cell.program.name for cell in report.branching(0) if len({what(p) for p in cell.paths}) == 1})

    def test_it_holds_for_every_two_paths_and_not_only_for_the_two_that_are_compared(self):
        for target in report.WITH_MODE:
            table = measure.load("corpus", target)
            for cell in report.cells("corpus"):
                name, start = cell.program.name, cell.start
                for wait in cores.TARGETS[target].waits:
                    price = {path: table[name, start, path.number]["on", wait][0]
                             - table[name, start, path.number]["off", wait][0] for path in cell.paths}
                    for one, other in itertools.permutations(cell.paths, 2):
                        if pairs.not_taken(one) > pairs.not_taken(other):
                            self.assertGreaterEqual(price[one], price[other], (target, name, start, wait))

    def test_it_is_no_law(self):
        """In some random programs the mode moves a difference the other way, for example because of a branch in an arm."""
        self.assertGreater(report.way_in_random_programs()["down at most"], 0)


class SameDifferences(unittest.TestCase):
    """Statements in docs/settings.md about settings that give the same differences."""

    @staticmethod
    def of(target, mode, wait):
        return {(c.program.name, c.start): report.difference("corpus", target, c, mode, wait)
                for c in report.cells("corpus") if len(c.paths) > 1}

    @staticmethod
    def of_all_paths(target, mode, wait):
        """How much longer each path takes than the first one."""
        table = measure.load("corpus", target)
        first = {key[:2]: counts[mode, wait][0] for key, counts in table.items() if key[2] == 0}
        return {key: counts[mode, wait][0] - first[key[:2]] for key, counts in table.items()}

    def test_hazard3_without_its_predictor_and_ibex_opentitan_with_the_mode_off(self):
        for wait in measure.WAITS:
            self.assertEqual(self.of_all_paths("hazard3-parameters", "none", wait), self.of_all_paths("ibex-opentitan", "off", wait))

    def test_overlapping_fetches_change_nothing_while_memory_answers_at_once(self):
        alone, overlapping = (measure.load("corpus", target) for target in (report.MAIN, "ibex-opentitan-overlap"))
        for wait in measure.WAITS:
            same = all(alone[key][mode, wait] == overlapping[key][mode, wait] for key in alone for mode in ("off", "on"))
            self.assertEqual(same, wait == 0, wait)

    def test_a_warm_cache_gives_the_counts_of_fast_memory(self):
        found = report.warm_cache()
        self.assertEqual(found["as in the main setting"], {wait: found["counts"] for wait in ("0", "1", "2")})

    def test_slower_data_memory_alone_adds_at_most_one_cycle_to_a_load_or_store(self):
        usual, slower = (measure.load("corpus", target) for target in (report.MAIN, "ibex-opentitan-slow-data"))
        for cell in measure.cells_of("corpus"):
            for path in cell.paths:
                accesses = sum(step.data is not None for step in path.steps)
                key = cell.program.name, cell.start, path.number
                for mode in ("off", "on"):
                    (before,), (after,) = usual[key][mode, 0], slower[key][mode, 0]
                    self.assertIn(after - before, range(1, accesses + 1) if accesses else [0], (key, mode))

    def test_with_the_mode_on_ct_add128_takes_one_time_at_one_start_address_only(self):
        """At 0 modulo 4 with fast memory, and at 2 if loads and stores alone take longer."""
        for target, start in ((report.MAIN, 0), ("ibex-opentitan-slow-data", 2)):
            found = {key: d for key, d in self.of(target, "on", 0).items() if key[0].startswith("ct_add128.")}
            self.assertEqual({key: d == 0 for key, d in found.items()}, {key: key[1] == start for key in found}, target)

    def test_with_the_mode_on_all_settings_with_a_mode_agree_at_full_speed(self):
        main = self.of_all_paths("ibex-opentitan", "on", 0)
        self.assertEqual(self.of_all_paths("cv32e40s", "on", 0), main)
        self.assertEqual(self.of_all_paths("cv32e40s-unhardened-pc", "on", 0), main)

    def test_three_codes_never_differ_in_total_without_a_predictor(self):
        """At 0 modulo 4. At 2 only one of them does not."""
        quiet = set(self.of("ibex-small", "none", 0))
        for target, settings in cores.TARGETS.items():
            if target == "hazard3-default":
                continue
            for mode, wait in itertools.product(settings.modes, settings.waits):
                for cell in report.cells("corpus"):
                    if report.differs("corpus", target, cell, mode, wait):
                        quiet.discard((cell.program.name, cell.start))
        self.assertEqual(quiet, {(f"ct_table_scan.clang15-{level}", start)
                                 for level, start in (("O1", 0), ("Os", 0), ("Oz", 0), ("O1", 2))})


if __name__ == "__main__":
    unittest.main()
