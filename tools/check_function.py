#!/usr/bin/env python3
"""Look for branches on a secret in your own function, and measure whether the time of a call shows them.

  python3 tools/check_function.py FILE FUNCTION --secret 0 --call 0,5,9 --call 1,5,9 [-- -O2]

FILE is a C file, which clang-18 compiles for RV32IMC with the options behind --, or an object file for
RV32IMC of any compiler. Each --call holds the arguments of one call, at most four. An argument is a
number of 32 bits, or @ and bytes in base 16 for a pointer to these bytes, where @00x512 stands for 512
bytes of zero. A number of 64 bits takes two arguments, the lower half first. --secret names the secret
arguments by position. Behind a pointer the bytes are the secret. The calls may differ in the secret only.

The list of instructions that depend on a secret comes from the model in ctcycles/isa.py, the cycles from
the simulated core, with memory that answers at once. Both speak about these calls only. If they show
nothing, other calls still can.
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ctcycles import bench, cores, isa, layout, listing, measure, programs, trace  # noqa: E402
from ctcycles.elf import Elf  # noqa: E402
import download  # noqa: E402

CORES = {"ibex-opentitan": "Ibex, configuration opentitan, cache off", "cv32e40s": "CV32E40S with PC hardening",
         "cv32e40s-unhardened-pc": "CV32E40S without PC hardening"}
SHOWN_BY = {"branch": "branch", "jump": "jump", "load": "address of a load", "store": "address of a store",
            "div": "division"}
MOST_ARGUMENTS = 4
ROOM, MOST_BYTES = 0x4000, 0x3000  # from one pointer to the next, and what a call can give there. Behind it nothing may be used.
STACK = layout.BUFFER_BASE + MOST_ARGUMENTS * ROOM + 0x100  # where the stack ends. The bench keeps the arguments below.


# ---------------------------------------------------------------- from a file to machine code

def run_tool(words, problem):
    """Run the compiler or the linker. What it complains about goes to the reader."""
    if not shutil.which(words[0]):
        raise SystemExit(f"{words[0]} is missing (on Ubuntu 24.04: apt-get install clang-18 lld-18)")
    if subprocess.run(words).returncode:
        raise SystemExit(problem)


def link(source, function, options, start=0):
    """The machine code of a function at an address that is `start` modulo 4, and the symbols in it."""
    if not source.is_file():
        raise SystemExit(f"there is no file {source}")
    with tempfile.TemporaryDirectory() as folder:
        made, script, linked = (Path(folder) / name for name in ("function.o", "place.ld", "function.elf"))
        if source.suffix == ".c":
            run_tool(["clang-18", "--target=riscv32-unknown-elf", "-march=rv32imc", "-mabi=ilp32", "-ffreestanding",
                      "-ffunction-sections", "-mno-relax", "-msmall-data-limit=0", *options, "-c", source, "-o", made],
                     f"clang-18 could not compile {source}")
        elif source.read_bytes()[:4] == b"\x7fELF":
            shutil.copy(source, made)
        else:
            raise SystemExit(f"{source} is neither a C file (.c) nor an object file")
        section = section_of(function, made, source)
        for shift in (start, 2 - start):  # the other one if what stands in front of the function has an odd number of half-words
            script.write_text(f"""SECTIONS {{
  /DISCARD/ : {{ *(.comment .note* .riscv.attributes .eh_frame*) }}
  .text {layout.CODE_BASE + shift:#x} : {{ *("{section}") INPUT_SECTION_FLAGS(SHF_EXECINSTR) *function.o(*) }}
  .data {layout.DATA_BASE:#x} : {{ INPUT_SECTION_FLAGS(SHF_ALLOC) *function.o(*) *(COMMON) }}
}}
""")
            run_tool(["ld.lld-18", "-m", "elf32lriscv", "--no-relax", "--gc-sections", "-e", function, "-T", script,
                      "-o", linked, made], f"ld.lld-18 could not link {source}. The function has to come without a library.")
            elf = Elf.read(linked)
            symbols = elf.symbols()
            if any(address + len(data) > layout.BUFFER_BASE for address, data in elf.loaded()):
                raise SystemExit(f"the tables and variables of {source} take more than 64 KB")
            if symbols[function].address % 4 == start:
                code = programs.Code(symbols[function].address, tuple((a, bytes(d)) for a, d in elf.loaded()))
                return code, symbols
    raise SystemExit(f"{function} cannot begin at {start} modulo 4. The file asks for an alignment that rules it out.")


def section_of(function, made, source):
    """The section of an object file in which a function stands. Firmware often keeps some functions in one of their own."""
    try:
        symbols = Elf.read(made).symbols()
    except ValueError:
        raise SystemExit(f"{source} is not an object file for RV32IMC") from None
    if function not in symbols or not symbols[function].section:
        raise SystemExit(f"{source} has no function {function}")
    return symbols[function].section


# ---------------------------------------------------------------- the calls

def argument(text):
    """A number of 32 bits, or the bytes behind a pointer."""
    text = text.strip()
    try:
        if text.startswith("@"):
            data, _, times = text[1:].partition("x")
            if len(data) // 2 * int(times or 1) > MOST_BYTES:
                raise SystemExit(f"at most {MOST_BYTES} bytes can stand behind a pointer")
            return bytes.fromhex(data) * int(times or 1)
        value = int(text, 0)
    except ValueError:
        raise SystemExit(f"{text!r} is neither a number such as 9, -9 or 0x9 nor @ and pairs of digits in base 16") from None
    if not -2 ** 31 <= value < 2 ** 32:
        raise SystemExit(f"{text} has more than 32 bits. A number of 64 bits takes two arguments, the lower half first.")
    return value & 0xFFFFFFFF


def function_of(name, calls, secret):
    """What the model has to know: the calls, and which arguments and buffers are secret."""
    calls = [[argument(part) for part in call.split(",")] for call in calls]
    count = len(calls[0])
    if count > MOST_ARGUMENTS or any(len(call) != count for call in calls):
        raise SystemExit(f"every call needs the same number of arguments, at most {MOST_ARGUMENTS}")
    if not set(secret) <= set(range(count)):
        raise SystemExit(f"--secret takes the position of an argument, from 0 to {count - 1} here")
    for position, values in enumerate(zip(*calls)):
        if len({len(value) if isinstance(value, bytes) else None for value in values}) > 1:
            raise SystemExit(f"argument {position} has to be a number in every call, or a pointer to the same number of bytes")
        if position not in secret and len(set(values)) > 1:
            raise SystemExit("the calls may differ in the secret arguments only, name these with --secret")
    if len(set(map(tuple, calls))) < 2:
        raise SystemExit("two calls with different secrets are the least")
    pointers = [position for position, value in enumerate(calls[0]) if isinstance(value, bytes)]
    place = {position: layout.BUFFER_BASE + n * ROOM for n, position in enumerate(pointers)}
    return programs.Function(
        name, tuple(p for p in secret if p not in place), tuple(n for n, p in enumerate(pointers) if p in secret),
        tuple(programs.Input(f"call{n}", tuple(place.get(p, value) for p, value in enumerate(call)),
                             tuple((place[p], call[p]) for p in pointers), (), None) for n, call in enumerate(calls)))


def cell_of(name, code, function):
    """A cell as ctcycles/measure.py knows them. The group says that the model gives the expected results."""
    program = programs.Program(name, name, "control", (), (), 0, {code.entry % 4: code})
    return measure.cells_from([program], {name: function})[0]


# ---------------------------------------------------------------- what depends on a secret

class Watch(isa.Machine):
    """The model, which also notes the two registers that each instruction reads. They decide how long a division takes.
    It stops where a function reads or writes behind the bytes that a call gives, because there it would find others."""

    def __init__(self, segments):
        super().__init__(segments)
        self.read_by_step = []
        self.given = [(address, len(data)) for address, data in segments if address >= layout.BUFFER_BASE]

    def _execute(self, instruction):
        base = self.registers[instruction.rs1]
        self.read_by_step.append((base, self.registers[instruction.rs2]))
        if instruction.kind in ("load", "store"):
            self.look_at(instruction.kind, base + instruction.imm & isa.MASK, isa.SIZE[instruction.name[1]])
        return super()._execute(instruction)

    def look_at(self, kind, address, size):
        if layout.CODE_BASE <= address < layout.BUFFER_BASE or STACK <= address <= layout.STACK_TOP - size:
            return  # its own tables and variables, or its stack
        for n, (begin, length) in enumerate(self.given, 1):
            if 0 <= address - begin <= length - size:
                return
            if 0 <= address - begin < ROOM:
                many = f"{size} byte{'s' * (size > 1)}"
                raise SystemExit(f"the function {kind}s {many} at offset {address - begin} behind pointer number {n}, for "
                                 f"which this call gives {length} bytes. Give as many bytes as it uses. @00x512 stands for 512 "
                                 "bytes of zero.")
        raise SystemExit(f"the function {kind}s at {address:#x}. No call gives it such an address.")


def depending_on_a_secret(code, function):
    """The branches, jumps, addresses and divisions into which a secret flows as data, and those that differ between two of the
    calls, in the order of the code, with the number of times that each was taken and not taken. The marks of the model do not
    follow branches. The second kind catches many of the values that a branch on a secret has chosen, but not one that is used
    on one side of it only."""
    marked, seen, directions = set(), {}, {}
    for case in function.inputs:
        machine, times = trace.prepared(code, function, case, Watch), Counter()
        steps = machine.call(code.entry, case.arguments, trace.RETURN_ADDRESS)
        for step, read in zip(steps, machine.read_by_step, strict=True):
            instruction = step.instruction
            if instruction.kind not in SHOWN_BY:
                continue
            if step.secret:
                marked.add(instruction)
            decides = {"branch": step.taken, "jump": step.next, "div": read}.get(instruction.kind, step.data)
            seen.setdefault((instruction, times[instruction]), set()).add(decides)
            times[instruction] += 1
            directions.setdefault(instruction, Counter())[step.taken] += 1
    differ = {instruction for (instruction, _), values in seen.items() if len(values) > 1}
    return sorted(((i, directions[i]) for i in marked | differ), key=lambda item: item[0].address)


# ---------------------------------------------------------------- the time

def cycles(cell, target):
    """The cycles of every call with the mode off and on, in the order of the calls. Every call runs twice, and both have
    to do what the model says. The second one counts."""
    inputs, out = cell.function.inputs, []
    paths = [cell.path_of(case.name).steps for case in inputs]
    expected = [(bench.path_hash(step.instruction.address for step in steps), len(steps)) for steps in paths]
    for mode in ("off", "on"):
        try:
            outcomes = bench.run(target, mode, 0, [(cell.program, cell.start, bench.repeat(inputs, target))])
        except bench.BenchFailed as problem:
            if "no end after" in str(problem):
                raise SystemExit("a call takes too long. The test bench stops after 200,000 cycles for two calls.") from None
            outcomes = []
        same = [{(call.path_hash, call.instructions) for call in outcome.calls} for outcome in outcomes]
        if same != [{path} for path in expected]:
            raise SystemExit("the second of two equal calls does something else than the first. The function keeps something "
                             "from one call to the next, and this tool cannot judge such a function.")
        out.append([outcome.calls[-1].cycles for outcome in outcomes])
    return out


def verdict(off, on):
    differs = {"off": len(set(off)) > 1, "on": len(set(on)) > 1}
    return {(False, False): "The total time is the same for all calls, with the mode off and with it on.",
            (False, True): "The total time differs with the mode on only. In these calls the mode exposes the secret.",
            (True, False): "The total time differs with the mode off only. In these calls the mode hides the secret.",
            (True, True): "The total time differs with the mode off and with it on."}[differs["off"], differs["on"]]


# ---------------------------------------------------------------- the answer

def place_of(address, function, symbols):
    """An address as an offset into its function, with a name if it is another one than the function of the reader."""
    begin, own, name = max(((s.address, s.name == function, s.name) for s in symbols.values()
                            if s.address <= address and s.name[0] not in "$."),  # $x marks code, .L a place in a function
                           default=(layout.CODE_BASE, False, "code"))
    return f"{address - begin:#x}" if own else f"{name}+{address - begin:#x}"


def main():
    own, options = sys.argv[1:], []
    if "--" in own:
        own, options = own[:own.index("--")], own[own.index("--") + 1:]
    # A call can begin with a minus sign, which argparse would take for the name of an option.
    own = [f"--call={word}" if before == "--call" else word for before, word in zip([None, *own], own) if word != "--call"]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("function")
    parser.add_argument("--secret", type=int, action="append", required=True, help="position of a secret argument, from 0")
    parser.add_argument("--call", action="append", required=True, help="the arguments of one call")
    parser.add_argument("--core", choices=CORES, default="ibex-opentitan")
    parser.add_argument("--start", type=int, choices=programs.STARTS, default=0, help="address modulo 4")
    chosen = parser.parse_args(own)

    function = function_of(chosen.function, chosen.call, chosen.secret)
    code, symbols = link(chosen.file, chosen.function, options, chosen.start)
    try:
        found = depending_on_a_secret(code, function)
        cell = cell_of(chosen.function, code, function)
    except (isa.Undecodable, isa.WrongPath) as problem:
        raise SystemExit("the model cannot run this. It knows RV32IMC without fence, ecall and ebreak, the memory that the calls "
                         f"give, and at most 100,000 instructions in a call: {problem}") from None
    model = cores.TARGETS[chosen.core].model
    download.download(cores.MODELS[model].source)
    cores.build(model)

    paths = len(cell.paths)
    size = symbols[chosen.function].size
    print(f"\n{chosen.function}: {size} bytes, {paths} path{'s' * (paths > 1)} in {len(chosen.call)} calls\n")
    print("Depends on a secret:" if found else "No branch, address or division depends on a secret in these calls.")
    for instruction, directions in found:
        text = listing.text(instruction, lambda address: f", {place_of(address, chosen.function, symbols)}")
        seen = f", taken {directions[True]} and not taken {directions[False]} times" if instruction.kind == "branch" else ""
        place = place_of(instruction.address, chosen.function, symbols)
        print(f"  {place:>6}  {text:24}{SHOWN_BY[instruction.kind]}{seen}")

    off, on = cycles(cell, chosen.core)
    print(f"\nCycles of a call on {CORES[chosen.core]}, with memory that answers at once:")
    print(f"  {'mode off':10}{'mode on':10}{'path':6}call")
    for n, text in enumerate(chosen.call):
        print(f"  {off[n]:<10}{on[n]:<10}{cell.path_of(f'call{n}').number:<6}{text}")
    print(f"\n{verdict(off, on)}")
    if found:
        print("What the list names is there in both states. docs/repairs.md says what helps. Run this again after a repair,\n"
              "because a branch can hide others behind it.")


if __name__ == "__main__":
    main()
