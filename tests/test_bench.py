"""The bench has to notice when something is wrong, and a sample has to give the committed counts."""
import shutil
import subprocess
import tempfile
import unittest
from functools import cache
from pathlib import Path
from unittest import mock

from ctcycles import assembly, bench, cores, fetch, layout, measure, pairs, programs, report, rule

TARGET = "hazard3-parameters"  # the smallest model


@cache
def cell(group, name, start=0):
    return next(c for c in measure.cells_of(group) if c.program.name == name and c.start == start)


def job(c, inputs, target=TARGET):
    return [(c.program, c.start, bench.repeat(inputs, target))]


def run(c, inputs, target=TARGET, mode="none"):
    return bench.run(target, mode, 0, job(c, inputs, target))


def cells_made_of(name, code, start=0):
    """The cells of a program that is not stored, from its machine code."""
    entry = layout.CODE_BASE + start
    program = cell("control", "control.branch-free").program._replace(
        name=name, size=len(code), code={start: programs.Code(entry, ((entry, code),))})
    return measure.cells_from([program], assembly.functions())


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
        """Hazard3 shows an illegal instruction at its trace port. On CV32E40S the bench sees only a jump to the trap handler."""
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

    def test_a_core_that_was_changed_is_refused(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(cores, "THIRD_PARTY", Path(folder)):
            core = Path(folder) / "core"
            core.mkdir()

            def git(*arguments):
                identity = ("-c", "user.name=test", "-c", "user.email=test", "-c", "commit.gpgsign=false")
                return subprocess.run(["git", "-C", core, *identity, *arguments], check=True, capture_output=True, text=True).stdout

            (core / "core.sv").write_text("as published")
            git("init", "--quiet"), git("add", "."), git("commit", "--quiet", "--message", "the core")
            commit = git("rev-parse", "HEAD").strip()
            check = cores.check_source.__wrapped__  # without its memory
            check("core", commit)
            for name, wanted, reason in (("core", "another", "not an unchanged"), ("no-core", commit, "is missing")):
                with self.assertRaisesRegex(SystemExit, reason):
                    check(name, wanted)
            for file, text in (("core.sv", "changed"), ("another.sv", "added")):
                (core / file).write_text(text)
                with self.assertRaisesRegex(SystemExit, "not an unchanged"):
                    check("core", commit)
                git("stash", "--include-untracked")
                check("core", commit)

    def test_two_calls_that_take_different_times_are_noticed(self):
        """The function leaves a word below the stack pointer. The next call finds it there, and its branch to the next
        instruction goes the other way."""
        code = bytes.fromhex("032601ff"   # lw   a2, -16(sp)
                             "8546"       # li   a3, 1
                             "2328d1fe"   # sw   a3, -16(sp)
                             "09c2"       # beqz a2, 1f
                             "8280")      # 1: ret
        with self.assertRaisesRegex(measure.WrongPath, "the last two calls take 10 and 9 cycles"):
            measure.measure(cells_made_of("control.leaves-a-word", code), TARGET, (0,), 1)

    def test_a_path_that_the_model_does_not_know_is_noticed(self):
        """One step too few, and one step that is another one."""
        c = cell("control", "control.branch-free")
        for change in (lambda steps: steps[:-1], lambda steps: steps[:-1] + steps[-2:-1]):
            paths = tuple(p._replace(steps=change(p.steps)) for p in c.paths)
            with self.assertRaises(measure.WrongPath):
                measure.counts([c._replace(paths=paths)], job(c, c.function.inputs), run(c, c.function.inputs))

    def test_two_times_for_one_path_are_noticed(self):
        """With the mode off Ibex divides by zero in fewer cycles than by one, on the same path."""
        c = cell("control", "control.divide")
        divisors = [i for i in c.function.inputs if i.arguments in ((0, 1), (1, 1))]
        by_path = measure.counts([c], job(c, divisors), run(c, divisors, "ibex-opentitan", "off"))
        with self.assertRaisesRegex(measure.WrongPath, "took 7,42 cycles"):
            measure.refuse_two_times(by_path)


class Turns(unittest.TestCase):
    def test_a_loop_that_never_settles(self):
        """On Hazard3 with its branch predictor this loop takes turns between 14 and 13 cycles, and the replay with it."""
        code = bytes.fromhex("8d47"   # li   a5, 3
                             "fd17"   # 1: addi a5, a5, -1
                             "fdff"   # bnez a5, 1b
                             "8280")  # ret
        target, cells = "hazard3-default", cells_made_of("control.takes-turns", code, start=2)
        with self.assertRaisesRegex(measure.WrongPath, "the last two calls take 13 and 14 cycles"):
            measure.measure(cells, target, (0,), 1)
        found = measure.measure(cells, target, (0,), 1, settled=False)["none", 0]
        (path,), guest = cells[0].paths, bench.load_guests()[cores.MODELS[target].guest]
        predicted = fetch.predict(target, rule.COSTS[target, "none"], 0, path, cells[0].program.code[2], guest)
        self.assertEqual((found, predicted), ({("control.takes-turns", 2, 0): {14}}, 14))

    def test_overlapping_fetches_on_cv32e40s(self):
        """The time of a call can depend on the call before it, so docs/settings.md has no table for this."""
        target, c = "cv32e40s-overlap", cell("corpus", "ct_sel_and_or.clang15-O1")
        settings = cores.TARGETS["cv32e40s"]._replace(overlap=8, calls=6)
        falls_through = next(i for i in c.function.inputs if i.name == c.paths[1].inputs[0])
        with mock.patch.dict(cores.TARGETS, {target: settings}):
            outcome, = bench.run(target, "off", 1, job(c, [falls_through], target))
        self.assertEqual([call.cycles for call in outcome.calls], [15, 14] * 3)

    def test_there_the_mode_can_push_the_other_way(self):
        """In the settings with a table no difference of the corpus goes down. Here one goes from -1 to -3."""
        target, c = "cv32e40s-overlap", cell("corpus", "ct_cmovznz_u64.clang17-Oz")
        falls_through, jumps = (path.number for path in pairs.pair_of(c))
        with mock.patch.dict(cores.TARGETS, {target: cores.TARGETS["cv32e40s"]._replace(overlap=8)}):
            found = measure.measure([c], target, (1,), 1)
        times = [found[mode, 1][c.program.name, 0, path] for mode in ("off", "on") for path in (falls_through, jumps)]
        self.assertEqual(times, [{85}, {86}, {89}, {92}])

    def test_a_warm_cache_in_front_of_slower_memory(self):
        """It stands for fast memory no longer, so docs/settings.md stops at two extra cycles per fetch."""
        target, c = "ibex-opentitan-warm-cache", cell("corpus", "ct_table_scan.clang15-Os")
        fast = measure.load("corpus", "ibex-opentitan")
        found = measure.measure([c], target, (3,), 1)["off", 3]
        self.assertTrue(any(cycles != set(fast[key]["off", 0]) for key, cycles in found.items()))
        with self.assertRaisesRegex(measure.WrongPath, "the last two calls take 10 and 9 cycles"):
            measure.measure([cell("corpus", "ct_csubq.clang15-O1")], target, (5,), 1)


class Arms(unittest.TestCase):
    def test_the_same_instructions_on_other_registers(self):
        """Both arms load two words and store one of them. The one that stores the word loaded last has to wait for it, so with
        the mode on and memory that answers at once it takes one cycle more. The programs with two equal arms use copies, down to
        the registers."""
        first, second = "9441" "d841" "94c5", "9441" "d841" "98c5"  # lw a3, 0(a1); lw a4, 4(a1); sw a3, 8(a1) or sw a4, 8(a1)
        prototype = next(p for p in programs.load_programs("assembly") if p.group == "arms")
        for taken, later in ((second, 1), (first, 0)):
            code = bytes.fromhex("09c5" + first + "29a0" + taken + "09a0"  # beqz a0, 1f; ...; j 2f; 1: ...; j 2f
                                 "3285" "8280")                            # 2: mv a0, a2; ret
            c, = measure.cells_from([prototype._replace(name="arms", size=len(code), code={
                0: programs.Code(layout.CODE_BASE, ((layout.CODE_BASE, code),))})], assembly.functions())
            falls_through, jumps = pairs.pair_of(c)
            for target in ("ibex-opentitan", "cv32e40s"):
                found = measure.measure([c], target, (0,), 1)["on", 0]
                (fell,), (jumped,) = (found["arms", 0, path.number] for path in (falls_through, jumps))
                costs = rule.COSTS[target, "on"]
                self.assertEqual(jumped - fell, later, target)
                self.assertEqual(rule.predict(jumps.steps, costs) - rule.predict(falls_through.steps, costs), later, target)

    def test_registers_renamed_one_to_one(self):
        """The second arm is the first one with other registers, constants and offsets. With the mode on both take the same time."""
        cells = measure.cells_of("renamed")
        self.assertEqual(len(cells), 120)
        for target in ("ibex-opentitan", "cv32e40s"):
            for (mode, wait), counts in measure.measure(cells, target, (0, 1, 2, 3), 2).items():
                same = sum(counts[c.program.name, 0, 0] == counts[c.program.name, 0, 1] for c in cells)
                self.assertEqual(same, len(cells) if mode == "on" else 0, (target, mode, wait))


class BehindALoad(unittest.TestCase):
    def test_with_slower_data_memory_a_taken_branch_costs_one_cycle_less(self):
        """On Ibex with the mode off, because the core already fetches the target while the branch waits (ibex_id_stage.sv). A branch
        that needs the loaded value gains nothing. These branches lead to the next instruction, so nothing but their own cost is left.
        The second target is wide and not aligned."""
        prototype = next(p for p in programs.load_programs("assembly") if p.group == "arms")
        # lw a3, 0(a1)   or sw a2, 0(a1)   or nop, sw a0, 0(a1), lw a0, 0(a1)
        for access, less in (("9441", 1), ("90c1", 1), ("0100" "88c1" "8841", 0)):
            for start, behind in ((0, "8280"), (2, "13061600" "8280")):  # ret, or addi a2, a2, 1 before it
                code, entry = bytes.fromhex(access + "09c1" + behind), layout.CODE_BASE + start  # beqz a0, 1f; 1: ...
                c, = measure.cells_from([prototype._replace(name="arms", size=len(code), code={
                    start: programs.Code(entry, ((entry, code),))})], assembly.functions())
                falls_through, jumps = pairs.pair_of(c)
                extra = 2 if start else 1
                for target, extra in (("ibex-opentitan", extra), ("ibex-opentitan-slow-data", extra - less)):
                    found = measure.measure([c], target, (0,), 1)
                    (jumped,), (fell,) = (found["off", 0]["arms", start, path.number] for path in (jumps, falls_through))
                    self.assertEqual(jumped - fell, extra, (access, start, target))
                    self.assertEqual(*(found["on", 0]["arms", start, path.number] for path in (jumps, falls_through)))


def to_the_next_instruction(code):
    """The same machine code, but every branch leads to the instruction right after it. The code holds no data."""
    out, at = b"", 0
    while at < len(code):
        size = 4 if code[at] & 3 == 3 else 2
        word = int.from_bytes(code[at:at + size], "little")
        if word & 0x7F == 0x63:                                # beq and the like, 4 bytes further
            word = word & ~0xFE000F80 | 1 << 9
        elif size == 2 and word & 3 == 1 and word >> 14 == 3:  # c.beqz and c.bnez, 2 bytes further
            word = word & ~0x1C7C | 1 << 3
        out += word.to_bytes(size, "little")
        at += size
    return out


class BranchToNext(unittest.TestCase):
    """The random programs, with every branch leading to the next instruction. So every secret executes the same instructions, and
    only the direction of the branches is left to tell the secrets apart."""

    def test_the_mode_hides_the_direction_in_every_setting(self):
        listing = [p for p in programs.load_programs("assembly") if p.group == "random"][:24]
        cells = [c for c in measure.cells_from([p._replace(code={start: code._replace(segments=tuple(
            (address, to_the_next_instruction(data)) for address, data in code.segments)) for start, code in p.code.items()})
            for p in listing], assembly.functions()) if len(c.paths) > 1]
        self.assertEqual(len({c.program.name for c in cells}), 19)  # in the others no secret decides a branch
        for c in cells:
            self.assertEqual(len({tuple(s.instruction.address for s in path.steps) for path in c.paths}), 1, c.program.name)
        for target in report.WITH_MODE:
            some = cells[:4] if cores.TARGETS[target].warm_up else cells  # a run with a warm cache is long
            for (mode, wait), found in measure.measure(some, target, cores.TARGETS[target].waits, 2).items():
                times = {}
                for (program, start, _), cycles in found.items():
                    times.setdefault((program, start), set()).update(cycles)
                differ = sum(len(cycles) > 1 for cycles in times.values())
                with self.subTest(target=target, mode=mode, wait=wait):
                    if mode == "on":
                        self.assertEqual(differ, 0)
                    else:
                        self.assertGreater(differ, len(some) / 2)


class AroundTheCall(unittest.TestCase):
    """The start program runs a nop right before the clock starts, and stops the clock with the first instruction after the return.
    While other instructions run there, a core can fetch more or less ahead."""

    @staticmethod
    def with_other_instructions(code, instead_of="13000000", place="call_site", distance=-8):  # the nop
        guests = {}
        for name, guest in bench.load_guests().items():
            at = 2 * (int(guest[place], 16) - int(guest["address"], 16) + distance)
            if guest["image"][at:at + len(code)] == instead_of:  # a start program without these instructions is left out
                guests[name] = guest | {"image": guest["image"][:at] + code + guest["image"][at + len(code):]}
        return mock.patch.object(bench, "load_guests", lambda: guests)

    def test_a_division_in_front_moves_every_count_alike(self):
        """On slower memory that serves one fetch at a time every call is then shorter by the same number of cycles, so no
        difference between two paths changes."""
        listing, functions = programs.load_group("corpus")
        chosen = "ct_add128", "ct_sel_and_or", "ct_decompose_wrap", "ct_xts_double"
        cells = [c for c in measure.cells_from([p for p in listing if p.function in chosen], functions) if len(c.paths) > 1]
        self.assertEqual(len({c.program.name for c in cells}), 8)
        for target, shift in (("ibex-opentitan", {0: 0, 1: 2, 3: 6}), ("cv32e40s", {0: 0, 1: 1, 3: 3})):
            table = measure.load("corpus", target)
            with self.with_other_instructions("b3439402"):  # div t2, s0, s1
                measured = measure.measure(cells, target, tuple(shift), 2)
            for (mode, wait), found in measured.items():
                self.assertEqual({min(table[key][mode, wait]) - min(cycles) for key, cycles in found.items()}, {shift[wait]},
                                 (target, mode, wait))

    def test_with_overlapping_fetches_a_jump_in_front_can_change_a_difference(self):
        target, c = "ibex-opentitan-overlap", cell("corpus", "ct_cmovznz_u64.clang17-O3", 2)
        key = c.program.name, 2
        table = measure.load("corpus", target)
        with self.with_other_instructions("6f004000"):  # j to the next instruction
            found = measure.measure([c], target, (1,), 1)["off", 1]
        order = [path.number for path in pairs.pair_of(c)]
        self.assertEqual([table[(*key, n)]["off", 1] for n in order], [[25], [27]])
        self.assertEqual([found[(*key, n)] for n in order], [{26}, {27}])

    def with_a_later_stop(self):
        """If the store of the result comes first, the clock stops one instruction later."""
        stop, result = "23240400", "2326a400"  # sw x0 and sw a0 to the bench
        return self.with_other_instructions(result + stop, instead_of=stop + result, place="return_site", distance=0)

    def test_with_overlapping_fetches_one_more_instruction_behind_it_can_change_a_difference(self):
        c = cell("corpus", "ct_sel_and_or.clang18-O1")
        for target, change in (("ibex-opentitan-overlap", -1), ("ibex-opentitan", 0)):
            table = measure.load("corpus", target)
            with self.with_a_later_stop():
                found = measure.measure([c], target, (0, 1, 2, 3), 1)
            for (mode, wait), counts in found.items():
                longer = [min(counts[c.program.name, 0, path.number]) - min(table[c.program.name, 0, path.number][mode, wait])
                          for path in pairs.pair_of(c)]
                self.assertEqual(longer[0] - longer[1], change if wait else 0, (target, mode, wait))

    def test_with_two_fetches_at_a_time_it_changes_many_differences(self):
        """The memories in the design of OpenTitan work like this. docs/settings.md has no table for it, because of what is shown
        here."""
        target, cells = "ibex-opentitan-two-at-a-time", [c for c in measure.cells_of("corpus") if len(c.paths) > 1]
        with mock.patch.dict(cores.TARGETS, {target: cores.TARGETS["ibex-opentitan-overlap"]._replace(overlap=2)}):
            usual = measure.measure(cells, target, (1,), 2)
            with self.with_a_later_stop():
                later = measure.measure(cells, target, (1,), 2)

        def difference(counts, c):
            falls_through, jumps = (min(counts[c.program.name, c.start, path.number]) for path in pairs.pair_of(c))
            return falls_through - jumps
        changed = {mode: sum(difference(usual[mode, 1], c) != difference(later[mode, 1], c) for c in cells) for mode in ("off", "on")}
        self.assertEqual((len(cells), changed), (62, {"off": 23, "on": 21}))

    def test_a_branch_between_the_calls_replaces_what_the_predictor_remembers(self):
        """After a call the branch predictor of Hazard3 can still hold a branch of the function. The start program goes back to the
        next call with a jump, which leaves it there. With a branch in its place, a difference changes at every speed."""
        target, c = "hazard3-default", cell("corpus", "ct_cmovznz_u64.clang17-O1")
        table = measure.load("corpus", target)
        jump, branch = "6ff01ffc", "e30000fc"  # j call, beq x0, x0, call
        with self.with_other_instructions(branch, instead_of=jump, place="return_site", distance=8):
            found = measure.measure([c], target, (0, 1, 2, 3), 1)
        for (mode, wait), counts in found.items():
            longer = [min(counts[c.program.name, 0, n]) - min(table[c.program.name, 0, n][mode, wait]) for n in (0, 1)]
            self.assertEqual(longer, [1 + wait, 0], wait)


class Address(unittest.TestCase):
    def test_four_bytes_further_a_count_can_change(self):
        """Ibex opentitan fetches lines of eight bytes, and the tables hold functions at 0 and 2 modulo 8 only."""
        target, name = "ibex-opentitan-slow-data", "ct_cmovznz_u64.clang17-O3"
        c = cell("corpus", name)
        (entry, code), = c.program.code[0].segments
        moved = programs.Code(entry + 4, ((entry + 4, code),))
        further, = measure.cells_from([c.program._replace(code={4: moved})], {c.function.name: c.function})
        here, there = (measure.measure([x], target, (1,), 1)["off", 1] for x in (c, further))
        self.assertEqual((here[name, 0, 0], there[name, 4, 0]), ({44}, {45}))


class LongerBranch(unittest.TestCase):
    def test_a_wait_that_disappears(self):
        """On CV32E40S without PC hardening `ret` waits for its register if a load wrote it right before the branch. With the
        mode on the branch is longer, and the wait is gone. So with memory that answers at once the mode adds one cycle here and
        not two."""
        code = bytes.fromhex("232e11fe"   # sw   ra, -4(sp)
                             "93771500"   # andi a5, a0, 1
                             "8320c1ff"   # lw   ra, -4(sp)
                             "91c3"       # beqz a5, 1f
                             "8280"       # ret
                             "0100"       # 1: nop
                             "8280")      # ret
        name, target = "control.wait", "cv32e40s-unhardened-pc"
        cells = cells_made_of(name, code)
        found = measure.measure(cells, target, (0,), 1)
        jumps, falls = sorted(cells[0].paths, key=pairs.not_taken)
        differences = []
        for mode in ("off", "on"):
            count = {path: found[mode, 0][name, 0, path.number] for path in (jumps, falls)}
            for path in count:
                self.assertEqual(count[path], {rule.predict(path.steps, rule.COSTS[target, mode])})
            differences.append(min(count[falls]) - min(count[jumps]))
        self.assertEqual(differences, [-2, -1])


@unittest.skipUnless(shutil.which("clang-18") and shutil.which("llvm-objcopy-18"), "clang-18 or llvm-18 is not installed")
class WrittenInAnotherWay(unittest.TestCase):
    def test_the_hidden_branch_depends_on_one_load(self):
        """The two pointers of ct_add128 may overlap, so clang loads y[0] again after it has stored x[0]. If they may not, it
        does without this load, and in the main setting the mode exposes the branch that it hides otherwise."""
        c = cell("corpus", "ct_add128.clang17-O1")  # clang 18 makes the same code at every level
        (entry, stored), = c.program.code[0].segments
        for word, same_code, expected in (("", True, [-1, 0]), ("restrict", False, [0, 2])):
            source = f"""typedef unsigned long long u64;
                         void add(u64 *{word} x, const u64 *{word} y)
                         {{ x[0] += y[0]; u64 carry = x[0] < y[0]; x[1] += y[1] + carry; }}"""
            for level in ("-O1", "-O2", "-O3", "-Os", "-Oz"):
                with tempfile.TemporaryDirectory() as folder:
                    subprocess.run(["clang-18", "--target=riscv32-unknown-elf", "-march=rv32imc", "-mabi=ilp32", "-mno-relax",
                                    level, "-c", "-x", "c", "-", "-o", f"{folder}/add.o"], input=source, check=True, text=True)
                    subprocess.run(["llvm-objcopy-18", "-O", "binary", "-j", ".text", f"{folder}/add.o", f"{folder}/add.bin"], check=True)
                    code = Path(f"{folder}/add.bin").read_bytes()
                self.assertEqual(code == stored, same_code, level)
                program = c.program._replace(size=len(code), code={0: programs.Code(entry, ((entry, code),))})
                other, = measure.cells_from([program], {c.function.name: c.function})
                found = measure.measure([other], "ibex-opentitan", (0,), 1)
                falls_through, jumps = (path.number for path in pairs.pair_of(other))
                self.assertEqual([min(found[mode, 0][program.name, 0, falls_through]) - min(found[mode, 0][program.name, 0, jumps])
                                  for mode in ("off", "on")], expected, (word, level))


class Sample(unittest.TestCase):
    """A few small programs at start address 0."""
    PROGRAMS = (("corpus", "ct_sel_and_or.clang15-O1"), ("corpus", "ct_add128.clang17-O1"),
                ("barrier", "ct_sel_and_or+asm_barrier.clang15-O1"), ("control", "control.divide"),
                ("arms", "arms.DH.2.6"), ("random", "random.0"))

    def compare(self, waits, seed):
        for target, settings in cores.TARGETS.items():
            for group, name in self.PROGRAMS:
                if not measure.is_measured(group, target):
                    continue
                c = cell(group, name)
                table = measure.load(group, target)
                jobs = [(c.program, 0, measure.runs_of(c, target))]
                for mode in settings.modes:
                    for wait in (w for w in waits if w in settings.waits):
                        found = measure.counts([c], jobs, bench.run(target, mode, wait, jobs, seed))
                        for (program, start, path), values in found.items():
                            self.assertEqual(sorted(values), table[program, start, path][mode, wait],
                                             (target, mode, wait, name))

    def test_the_committed_counts_come_back(self):
        self.compare(measure.WAITS, seed=0)

    def test_the_state_before_the_reset_does_not_matter(self):
        """Every register starts at a random value instead of zero."""
        self.compare((0,), seed=1)
        self.compare((0,), seed=2)

    def test_the_random_values_are_there(self):
        """The reset leaves the registers of this configuration alone, so a function can return what a register started with."""
        c, = cells_made_of("control.start-value", bytes.fromhex("6a85"    # mv   a0, s10
                                                                "8280"))  # ret
        jobs = job(c, [c.function.inputs[0]._replace(result=0)])
        bench.run(TARGET, "none", 0, jobs)
        for seed in (1, 2):
            with self.assertRaisesRegex(bench.BenchFailed, "wrong result"):
                bench.run(TARGET, "none", 0, jobs, seed)

    def test_a_fetch_from_before_the_reset_is_not_answered_after_it(self):
        """With a memory this slow the answer would come when the core already runs its program."""
        c = cell("corpus", "ct_sel_and_or.clang15-O1")
        for target, settings in cores.TARGETS.items():
            for mode in settings.modes if not settings.warm_up else ():
                for case in bench.run(target, mode, 12, job(c, c.function.inputs, target)):
                    self.assertEqual(case.calls[0].cycles, case.calls[1].cycles, (target, mode, case.input))


if __name__ == "__main__":
    unittest.main()
