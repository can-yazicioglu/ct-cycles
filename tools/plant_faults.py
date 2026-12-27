#!/usr/bin/env python3
"""Plant one fault at a time and see whether the check that is meant to catch it does.

Each fault changes one file in a copy of this repository. The command next to it has to fail, and
its output has to contain the words that name the reason, so that a check which fails for another
reason does not count. Before that, the same command has to pass on a copy without a fault. The copy
of a fault that was caught is deleted. Writes results/faults.tsv if all of them were caught.

Usage: python3 tools/plant_faults.py [--check] [name ...]      (the layer proof needs the packages in requirements.txt)
       python3 tools/plant_faults.py --table                   does the table belong to this list, and this list to the files?
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, NamedTuple

ROOT = Path(__file__).resolve().parent.parent
COPIES = ROOT / "build/faults"
OUTPUT = ROOT / "results/faults.tsv"
CORPUS_PYTHON = "third_party/constant-time-mcu/.venv/bin/python"


class Fault(NamedTuple):
    name: str
    layer: str
    what: str       # in plain words
    path: str       # of the changed file
    edit: Callable  # the text of the file to the text with the fault
    command: str    # has to fail
    reason: str     # a pattern that the output has to contain


def swap(old, new):
    """An edit that replaces a text which occurs exactly once."""
    def edit(text):
        if text.count(old) != 1:
            raise SystemExit(f"{text.count(old)} times in the file, expected once: {old}")
        return text.replace(old, new)
    return edit


def one_more(before):
    """An edit that adds one to the number after the first match of a pattern."""
    def edit(text):
        return re.sub(f"({before})(\\d+)", lambda m: m[1] + str(int(m[2]) + 1), text, count=1)
    return edit


def without_inputs(function, names):
    """An edit that takes inputs out of programs/corpus_inputs.json."""
    def edit(text):
        listing = json.loads(text)
        entry = next(f for f in listing if f["function"] == function)
        kept = [i for i in entry["inputs"] if i["name"] not in names]
        assert len(kept) == len(entry["inputs"]) - len(names)
        entry["inputs"] = kept
        return json.dumps(listing)
    return edit


def measured(group, target, wait=0):
    return f"python3 -m ctcycles.measure --check --groups {group} --targets {target} --waits {wait}"


def tested(name):
    return f"python3 -m unittest tests.{name}"


PREDICTED = "python3 -m ctcycles.predict --check"
CLAIMED = "python3 tools/check_claims.py"
REPORTED = "python3 -m ctcycles.report && "
SECOND = "python3 crosscheck/compare.py"
PROVED = f"{sys.executable} formal/prove.py --check"  # these three need the packages of requirements.txt
CORE_PROVED, CHECKED_AGAIN = (f"{sys.executable} formal/cores/{name}.py --check" for name in ("prove", "second"))
SMALL = "hazard3-parameters"  # the model that builds fastest

FAULTS = (
    # ---- the bench
    Fault("clock-starts-late", "bench", "The clock starts one cycle late.", "bench/bench.cpp",
          swap("if (marks_ % 2 == 1) started_ = cycle_;", "if (marks_ % 2 == 1) started_ = cycle_ + 1;"),
          measured("cost", SMALL), "DIFFERENT"),
    Fault("results-not-compared", "bench", "The result of the function is not compared.", "bench/bench.cpp",
          swap("if (input().returns && result != input().result)", "if (false)"),
          tested("test_bench.Alarms"), "FAIL: test_a_wrong_result_ends_the_run"),
    Fault("buffers-not-compared", "bench", "The buffers are not compared.", "bench/bench.cpp",
          swap("if (!memory_.holds(s))", "if (false)"),
          tested("test_bench.Alarms"), "FAIL: test_a_wrong_buffer_ends_the_run"),
    Fault("slower-memory", "bench", "Every access to memory waits one cycle more than asked for.", "bench/bench.cpp",
          swap("open_.push_back({address, wait_})", "open_.push_back({address, wait_ + 1})"),
          measured("cost", SMALL, 1), "DIFFERENT"),
    Fault("fetches-queue-up", "bench", "Fetches that should overlap wait for each other.", "bench/bench.cpp",
          swap("return overlap_ ? open_.size() < overlap_ : ", "return "),
          measured("corpus", "ibex-opentitan-overlap", 1), "DIFFERENT"),
    Fault("place-free-too-early", "bench", "A memory that takes two fetches takes a third one while it answers the first.",
          "bench/bench.cpp", swap("open_.size() < overlap_", "open_.size() - answers() < overlap_"),
          tested("test_bench.AroundTheCall"), "FAIL: test_with_two_fetches_at_a_time"),
    Fault("data-not-slower", "bench", "The slower data memory answers in the next cycle, too.", "bench/bench.cpp",
          swap("data_(options.data_wait)", "data_(0)"),
          measured("corpus", "ibex-opentitan-slow-data"), "DIFFERENT"),
    Fault("cache-stays-off", "bench", "The instruction cache is off where it should be on and warm.", "ctcycles/cores.py",
          swap('{"off": 0b01, "on": 0b11}', '{"off": 0b00, "on": 0b10}'),
          measured("corpus", "ibex-opentitan-warm-cache", 1), "DIFFERENT"),
    Fault("buffers-written-once", "bench", "The buffers are not written again before the second call.",
          "bench/bench.cpp",
          swap("for (const Segment& s : input().fill) memory_.load(s);",
               "if (outcome_.calls.size() == 1) for (const Segment& s : input().fill) memory_.load(s);"),
          measured("corpus", SMALL), "wrong buffer"),
    Fault("byte-stores-wrong", "bench", "A store writes the whole word instead of the bytes it names.",
          "bench/bench.cpp", swap("if (byte_enable >> i & 1) ram_[at + i]", "ram_[at + i]"),
          measured("corpus", SMALL), "wrong buffer"),
    Fault("seed-ignored", "bench", "No register starts at a random value.", "bench/bench.cpp",
          swap("randReset(options.seed ? 2 : 0)", "randReset(0)"),
          tested("test_bench.Sample.test_the_random_values_are_there"), "BenchFailed not raised"),
    Fault("dummies-without-seed", "bench", "The seeds of the dummy instructions do not reach the core.", "ctcycles/bench.py",
          swap('lines.append("run" if seed is None else f"run {seed:x}")', 'lines.append("run")'),
          tested("test_dummies.Sample"), "FAIL: test_the_first_seeds_give_the_committed_sums"),
    # ---- the ports of the cores
    Fault("mode-not-built-in", "port", "Ibex opentitan is built without its security features.",
          "ctcycles/cores.py",
          swap('", ".join(f".{k}({v})" for k, v in pairs)',
               '", ".join(f".{k}({0 if k == \'SecureIbex\' else v})" for k, v in pairs)'),
          measured("cost", "ibex-opentitan"), "the core reports mode"),
    Fault("wrong-configuration", "port", "Hazard3 gets a fast multiplier in the configuration without one.",
          "ctcycles/cores.py",
          swap('return "`define HAZARD3_CONFIG\\n"', 'return "`define HAZARD3_CONFIG .MUL_FAST(1),\\n"'),
          measured("cost", SMALL), "DIFFERENT"),
    Fault("parity-wrong", "port", "CV32E40S gets a wrong parity bit on its port for instructions.",
          "rtl/core_port_cv32e40s.sv",
          swap(".instr_rvalidpar_i   (~instr_rvalid_i)", ".instr_rvalidpar_i   (instr_rvalid_i)"),
          measured("cost", "cv32e40s"), "alert"),
    Fault("mode-swapped", "port", "The two settings of CV32E40S are swapped.", "ctcycles/cores.py",
          swap('"cv32e40s": Target("cv32e40s", {"off": 0x18, "on": 0x19})',
               '"cv32e40s": Target("cv32e40s", {"off": 0x19, "on": 0x18})'),
          measured("control", "cv32e40s"), "DIFFERENT"),
    # ---- the programs
    Fault("wrong-level", "programs", "The builds of constant-time-mcu for -O1 get the flags of -O2.",
          "tools/make_corpus.py",
          swap('spec | {"extra": extra}', 'spec | {"extra": extra, "level": spec["level"].replace("-O1", "-O2")}'),
          f"{CORPUS_PYTHON} tools/make_corpus.py --check", "differs from the published one"),
    Fault("one-bit-flipped", "programs", "One bit of a machine code is flipped, which turns an AND into an OR.",
          "programs/corpus.json",
          swap('[["110000","937615001385f6ff718d91c24d8d8280"]]', '[["110000","937615001385f6ff518d91c24d8d8280"]]'),
          measured("corpus", SMALL), "WrongOutput"),
    Fault("rare-inputs-missing", "programs", "ct_add128 has no input that takes its rare direction.",
          "programs/corpus_inputs.json",
          without_inputs("ct_add128", ("i0", "i1", "equal27", "equal28", "equal29", "equal30")),
          tested("test_trace.Secrets"), "FAIL: test_every_branch_on_a_secret_was_seen_in_both_directions"),
    # ---- the functional model
    Fault("offset-misread", "model", "A bit in the offset of a compressed branch lands in the wrong place.",
          "ctcycles/isa.py", swap("(12, 12, 8), (6, 5, 6), (2, 2, 5)", "(12, 12, 8), (6, 5, 6), (2, 2, 4)"),
          tested("test_isa"), "FAIL: test_every_compressed_encoding"),
    Fault("signed-comparison", "model", "sltu compares its operands as signed numbers.", "ctcycles/isa.py",
          swap('"sltu": lambda a, b: a < b,', '"sltu": lambda a, b: signed(a) < signed(b),'),
          tested("test_trace.Secrets"), "WrongOutput"),
    Fault("secrets-lost-in-memory", "model", "A secret that was stored is no longer marked when it is loaded.",
          "ctcycles/isa.py",
          swap("value_secret = secret or not self.secret_bytes.isdisjoint(range(address, address + size))",
               "value_secret = secret"),
          tested("test_trace.Secrets"), "FAIL: test_a_path_depends_on_the_secret_exactly_where_a_branch_does"),
    Fault("direction-forgotten", "model", "A path holds the executed addresses only.", "ctcycles/trace.py",
          swap("return tuple(s.instruction.address | s.taken for s in self.steps)",
               "return tuple(s.instruction.address for s in self.steps)"),
          measured("control", SMALL), "DIFFERENT"),
    Fault("secret-buffer-forgotten", "model", "The command for own functions takes the bytes behind a secret pointer for public.",
          "tools/check_function.py", swap("tuple(n for n, p in enumerate(pointers) if p in secret)", "()"),
          tested("test_check_function.KnownCode"), "FAIL: test_a_secret_behind_a_pointer"),
    # ---- the rule and its version for slower memory
    Fault("alignment-forgotten", "rule", "The extra cycle for an instruction across two words is missing, except after the call.",
          "ctcycles/rule.py",
          swap("return cycles + (following is not None and crosses_a_word(following))", "return cycles"),
          tested("test_rule.OnePath"), "FAIL: test_a_wide_instruction_across_two_words"),
    Fault("wrong-cost", "rule", "With the mode off, a branch that falls through costs 2 cycles on CV32E40S without PC hardening.",
          "ctcycles/rule.py",
          swap('("cv32e40s-unhardened-pc", "off"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=1,',
               '("cv32e40s-unhardened-pc", "off"): Costs(load=1, store=1, load_use=1, jump=2, taken=3, untaken=2,'),
          PREDICTED, "DIFFERENT"),
    Fault("jump-does-not-wait", "rule", "On CV32E40S a jump reads its register as late as other instructions.",
          "ctcycles/rule.py",
          swap("early = self.costs.jump_use if instruction.name == \"jalr\" else 0", "early = 0"),
          tested("test_rule.OnePath"), "FAIL: test_a_jump_to_a_register_waits"),
    Fault("queue-too-long", "rule", "The queue of Ibex small holds four words instead of three.",
          "ctcycles/fetch.py", swap("queue.asked - queue.head // 4 < 3", "queue.asked - queue.head // 4 < 4"),
          PREDICTED, "DIFFERENT"),
    Fault("line-freed-early", "rule", "Ibex opentitan can use a line buffer again one cycle too early.",
          "ctcycles/fetch.py", swap("queue.left.get(2 * line + 1, now) + 2", "queue.left.get(2 * line + 1, now) + 1"),
          PREDICTED, "random\tibex-opentitan\toff\t1\t[0-9]+\t[0-9]+\t4 programs"),
    Fault("request-taken-back", "rule", "A core can take back a request that the memory has not accepted.",
          "ctcycles/fetch.py",
          swap("            queue, asks = Queue(redirect[1], memory), True\n",
               "            queue, asks = Queue(redirect[1], memory), True\n            bus.offered = None\n"),
          PREDICTED, "DIFFERENT"),
    Fault("predictor-not-cleared", "rule", "The branch predictor of Hazard3 keeps an entry that was wrong.",
          "ctcycles/fetch.py", swap("                elif not step.taken:\n                    prediction = None\n", ""),
          PREDICTED, "DIFFERENT"),
    Fault("prediction-too-early", "rule",
          "The branch predictor of Hazard3 also acts when the core fetches only what lies after the branch.",
          "ctcycles/fetch.py", swap("not split and not passed:", "not split:"), PREDICTED, "DIFFERENT"),
    # ---- the report
    Fault("sign-ignored", "report", "A difference that turns its sign is not noticed.", "ctcycles/report.py",
          swap("if (off < 0) != (on < 0):", "if False:"),
          tested("test_report.Words"), "FAIL: test_each_word"),
    Fault("both-starts-counted", "report", "The main result counts every code twice, once for each start.",
          "ctcycles/report.py",
          swap("if len(cell.paths) > 1 and cell.start == start]", "if len(cell.paths) > 1]"),
          REPORTED + CLAIMED, r"README.md: not found: .*\b62\b"),
    Fault("two-secrets-only", "report", "Only the smallest and the largest secret are compared.", "ctcycles/report.py",
          swap("return len(set(counts(group, target, cell, mode, wait))) > 1",
               "return bool(pairs.pair_of(cell)) and difference(group, target, cell, mode, wait) != 0"),
          tested("test_report.Summary"), "FAIL: test_the_time_depends_on_the_secret_if_any_two_secrets_differ"),
    Fault("alignment-misjudged", "report", "Equal arms count as aligned alike if the first one is word aligned.",
          "ctcycles/report.py", swap("aligned = (int(first) - int(second)) % 4 == 0", "aligned = int(first) % 4 == 0"),
          REPORTED + CLAIMED, "docs/rule.md: this table is not the one of the results:\n. Place of the arms"),
    Fault("wrong-pair", "report", "Index 14 of a table is taken for the largest one.", "ctcycles/pairs.py",
          swap('{0: "smallest", 15: "largest"}', '{0: "smallest", 14: "largest"}'),
          REPORTED + SECOND, "verdicts: [0-9]+ of [0-9]+ differ"),
    # ---- the published numbers
    Fault("count-edited", "results", "One count in a table is changed by one.", "results/corpus/hazard3-parameters.tsv",
          one_more(r"ct_csubq\.clang15-O1\t0\t0\t"), measured("corpus", SMALL), "DIFFERENT"),
    Fault("readme-number", "results", "The README names one code too many.", "README.md",
          swap("exposes the branch in 14 of the 31", "exposes the branch in 15 of the 31"),
          CLAIMED, "README.md: not found"),
    Fault("second-count-edited", "results", "One count of the second simulator is changed by one.",
          "crosscheck/results/counts.tsv", one_more(r"ct_csubq\.clang15-O1\t0\ti0\t"),
          SECOND, "1 of [0-9]+ differ"),
    Fault("page-step-edited", "results", "One step on the interactive page begins a cycle later.", "docs/paths.json",
          one_more(r'"ibex-opentitan off 0":\[\d+,'), "python3 tools/make_page.py --check", "paths.json: DIFFERENT"),
    # ---- the proof
    Fault("circuit-leaves-early", "proof", "The circuit finishes at once when the second factor is zero.",
          "formal/prove.py",
          swap("    head, end = text.rsplit", '    text = text.replace("assign op_rdy = ", "assign op_rdy = '
               '!is_div && sign_preadj_done && ~|op_b_r || ")\n    head, end = text.rsplit'),
          PROVED, "differs from the new answers"),
    Fault("same-operands", "proof", "Both copies of the circuit get the same operands.", "formal/pair.sv",
          swap(".op_a(a``n), .op_b(b``n)", ".op_a(a1), .op_b(b1)"),
          PROVED, "differs from the new answers"),
    Fault("nothing-free", "proof", "No operation may differ between the copies, so the claim is empty.",
          "formal/pair.sv", swap("is_free = (`FREE >> code) & 1'b1;", "is_free = 1'b0;"),
          PROVED, "differs from the new answers"),
    Fault("no-start", "proof", "A statement about all states does not have to hold in the first one.", "formal/cores/prove.py",
          swap("left = [c for c in candidates if question.holds_at_first(c)]", "left = list(candidates)"),
          tested("test_core_proof").replace("python3", sys.executable), "FAIL: test_a_statement_that_does_not_hold_at_first_is_dropped"),
    Fault("divider-out-of-step", "proof", "The empty steps of a division are said to end after 32 steps and not after 33.",
          "formal/cores/pair_cv32e40s.sv", swap("6'd33 - shift[n] + count[n]", "6'd32 - shift[n] + count[n]"),
          f"{CORE_PROVED} cv32e40s", '"a difference is possible": true'),
    Fault("branches-left-out", "proof", "Every branch takes a run out of the claim.", "formal/cores/pair_cv32e40s.sv",
          swap("|branch_goes && way[0] != way[1]", "|branch_goes"),
          f"{CORE_PROVED} cv32e40s", '"a branch can go both ways": false'),
    Fault("addresses-forgotten", "proof", "A run in which the copies use other data addresses stays in the claim.",
          "formal/cores/pair_ibex.sv", swap("\n                                                      || |access && address[0] != address[1]", ""),
          f"{CORE_PROVED} ibex-opentitan", '"a difference is possible": true'),
    Fault("one-pair-of-operands", "proof",
          "In the source code of Ibex a division takes one step less for a single pair of operands.",
          "formal/cores/circuit.py", swap('        patches=(("rtl/ibex_cs_registers.sv",', """        patches=(("rtl/ibex_multdiv_fast.sv",
                  "= MD_COMP;\\n        div_counter_d    = 5'd31;",
                  "= MD_COMP;\\n        div_counter_d    = 5'd31 - 5'(op_a_i == 32'hCAFE1234 && op_b_i == 32'h00C0FFEE);"),
                 ("rtl/ibex_cs_registers.sv","""), f"{CORE_PROVED} ibex-opentitan", '"a difference is possible": true'),
    Fault("mode-off-in-the-proof", "proof", "The mode is off in both copies.", "formal/cores/circuit.py",
          swap("def ibex(mode=1,", "def ibex(mode=0,"), f"{CHECKED_AGAIN} ibex-opentitan", "an answer is not the wanted one|differs from the new"),
    Fault("statement-missing", "proof", "The list of registers that may differ lacks a word.", "results/statements/cv32e40s.txt",
          swap("\nex_stage_i.mul.mult_i.mulh_acc[32:0]", ""), f"{CHECKED_AGAIN} cv32e40s", "step +satisfiable"),
)


LAYERS = tuple(dict.fromkeys(fault.layer for fault in FAULTS))


def copy_of(name, own_build):
    """A copy of the tracked files. The sources of the cores are shared, and the built models too
    unless the fault is in a file from which they are built."""
    folder = COPIES / name
    if folder.exists():
        shutil.rmtree(folder)
    listing = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True, text=True).stdout
    for path in filter(None, listing.split("\0")):
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / path, folder / path)
    (folder / "third_party").symlink_to(ROOT / "third_party")
    if not own_build:
        (folder / "build").symlink_to(ROOT / "build")
    return folder


def run(command, folder):
    done = subprocess.run(command, cwd=folder, shell=True, capture_output=True, text=True,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    return done.returncode, done.stdout + done.stderr


def changes_a_model(fault):
    return fault.path.startswith(("bench/", "rtl/", "ctcycles/cores.py"))


def with_fault(fault, folder):
    before = (folder / fault.path).read_text()
    after = fault.edit(before)
    if after == before:
        raise SystemExit(f"{fault.name} changes nothing in {fault.path}")
    return after


def plant(fault, passed):
    if fault.command not in passed:
        code, output = run(fault.command, copy_of("none", False))
        if code:
            raise SystemExit(f"without a fault this fails: {fault.command}\n{output[-3000:]}")
        passed.add(fault.command)
    folder = copy_of(fault.name, changes_a_model(fault))
    (folder / fault.path).write_text(with_fault(fault, folder))
    code, output = run(fault.command, folder)
    if not code:
        return "MISSED"
    if not re.search(fault.reason, output):
        return "failed for another reason:\n" + output[-2000:]
    shutil.rmtree(folder)
    return "caught"


def check_table():
    """The table has to hold the answer "caught" for every fault of this file, and for no other. Each one also has to find its
    place in the files as they are now."""
    for fault in FAULTS:
        with_fault(fault, ROOT)
    lines = [tuple(line.split("\t")) for line in OUTPUT.read_text().splitlines()[1:]]
    same = lines == [(f.layer, f.name, f.what, shown(f), "caught") for f in FAULTS]
    print(f"{OUTPUT.name}: " + (f"{len(lines)} faults, all recorded as caught, and the place that each one changes is still there "
                                "(make faults plants them again)" if same else "does not belong to this list of faults"))
    return not same


def shown(fault):
    return fault.command.replace(sys.executable, "python3")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", help="only these faults", metavar="name")
    parser.add_argument("--check", action="store_true", help="do not write the table")
    parser.add_argument("--without", nargs="*", default=[], choices=LAYERS, help="leave out these layers")
    parser.add_argument("--table", action="store_true", help="plant nothing, compare the table with this list")
    options = parser.parse_args()
    unknown = set(options.names) - {f.name for f in FAULTS}
    if unknown:
        parser.error(f"no such fault: {' '.join(sorted(unknown))}")
    if options.table:
        return check_table()
    chosen = [f for f in FAULTS if (not options.names or f.name in options.names) and f.layer not in options.without]
    if any(CORPUS_PYTHON in f.command for f in chosen) and not (ROOT / CORPUS_PYTHON).exists():
        raise SystemExit("one of these faults is planted in a compiler run, and that needs make corpus first")
    passed, rows, status = set(), [("layer", "fault", "what", "check", "answer")], 0
    for fault in chosen:
        answer = plant(fault, passed)
        print(f"{fault.layer:9} {fault.name:26} {answer}", flush=True)
        status |= answer != "caught"
        rows.append((fault.layer, fault.name, fault.what, shown(fault), answer.splitlines()[0]))
    shutil.rmtree(COPIES / "none")
    print(f"{sum(row[-1] == 'caught' for row in rows)} of {len(chosen)} faults caught")
    if not options.check and len(chosen) == len(FAULTS) and not status:
        OUTPUT.write_text("\n".join("\t".join(row) for row in rows) + "\n")
    return status


if __name__ == "__main__":
    sys.exit(main())
