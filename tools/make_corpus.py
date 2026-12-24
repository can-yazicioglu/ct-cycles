#!/usr/bin/env python3
"""Rebuild the corpus of constant-time-mcu for RV32IMC and store the linked machine code.

The functions, their build and their inputs come from that repository at the pinned commit, except the
inputs of ctcycles/extra_inputs.py. This script links every object file for this test bench and groups
the builds that gave the same machine code. The other ways to write ct_add128 in repairs/ are built the
same way. It writes programs/corpus.json and programs/corpus_inputs.json, so that measuring needs no
compiler for RISC-V.
At the end it allows the compilers the instructions for bits as well, and compares.

Usage: third_party/constant-time-mcu/.venv/bin/python tools/make_corpus.py [--check]
"""
import argparse
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "third_party" / "constant-time-mcu"
sys.path[:0] = [str(ROOT), str(CORPUS)]

from ctcycles import extra_inputs, layout, measure, programs  # noqa: E402
from ctcycles.elf import Elf  # noqa: E402
from ctmcu import build, cell, functions, inputs, matrix, profiles, toolchains  # noqa: E402

PROFILE = "rv32imc"
VARIANTS = ("plain", "asm_barrier", "asm_volatile_barrier", "volatile_barrier")
REPAIRS = {path.stem.removeprefix("add128_"): path for path in sorted((ROOT / "repairs").glob("add128_*.c"))}
COMPILER_NAMES = {"llvm-15.0.6": "clang15", "llvm-17.0.6": "clang17", "ubuntu-clang-18.1.3": "clang18",
                  "llvm-23.1.7": "clang23"}
# Ibex opentitan also has these instructions for bits. The corpus does without them.
WITH_BITS = "-march=rv32imc_zba_zbb_zbc_zbs"
ELEMENT_SIZE = {"u8": 1, "u16": 2, "i16": 2, "u32": 4, "i32": 4, "u64": 8}


def recorded_hashes():
    """The hash of every object file as constant-time-mcu published it, by cell."""
    out = {}
    for log in ("cells.jsonl", "protections.jsonl"):
        for line in (CORPUS / "results" / log).read_text().splitlines():
            row = json.loads(line)
            if row["profile"] == PROFILE:
                out[row["function"], row["compiler"], row["level"], row["variant"]] = row["object_sha256"]
    return out


def link(objects, function, start, folder, sections):
    """Link one object file so that the code in these sections begins at the start offset."""
    script = Path(folder) / f"start{start}.ld"
    script.write_text(f"""SECTIONS {{
  .text {layout.CODE_BASE + start:#x} : {{ {objects[0]}({sections}) }}
  .helper {layout.HELPER_BASE:#x} : {{ *(.text .text.*) }}
  .data {layout.DATA_BASE:#x} : {{ *(.rodata .rodata.* .srodata .srodata.*)
                                   *(.data .data.* .sdata .sdata.*) *(.bss .bss.* .sbss .sbss.* COMMON) }}
  /DISCARD/ : {{ *(.comment .note* .riscv.attributes .eh_frame*) }}
}}
""")
    out = Path(folder) / f"start{start}.elf"
    subprocess.run([toolchains.LINKER, "-T", script, "-e", function, "-o", out, *objects], check=True)
    return Elf.read(out)


def llvm(tool, *arguments):
    return subprocess.run([f"/usr/lib/llvm-18/bin/llvm-{tool}", *arguments], check=True, capture_output=True,
                          text=True).stdout


def needs_helpers(path):
    """True when the object file refers to a symbol that it does not define."""
    return bool(llvm("nm", "-u", path).strip())


def text_alignment(path):
    """What the section .text of an object file asks of its address."""
    return next(int(row.split()[-1]) for row in llvm("readelf", "-S", path).splitlines() if " .text " in row)


def compile_one(spec, folder, extra=()):
    """One object file: a cell of constant-time-mcu, or a file of repairs/ with the same flags."""
    if spec["variant"] in REPAIRS:
        path = Path(folder) / "repair.o"
        record = build.compile_c(spec["compiler"], profiles.PROFILES[PROFILE], spec["level"],
                                 REPAIRS[spec["variant"]], path, extra)
        return record["object_sha256"], [str(path)]
    _, record = cell.build_cell(spec | {"extra": extra}, folder)
    return record["object_sha256"], record["_objects"]


def linked(objects, function, start, folder, sections=".text"):
    """The code of a function with its size, linked for this start offset."""
    if needs_helpers(objects[0]):
        objects = objects + [str(build.build_runtime(profiles.PROFILES[PROFILE], folder))]
    elf = link(objects, function, start, folder, sections)
    symbol = elf.symbols()[function]
    return programs.Code(symbol.address, tuple((a, bytes(d)) for a, d in elf.loaded())), symbol.size


def build_one(spec):
    """The code of one build at both start offsets."""
    with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as other:
        object_hash, objects = compile_one(spec, folder)
        found = [linked(objects, spec["function"], 0, folder)]
        sections = ".text"
        if text_alignment(objects[0]) > 2:
            # The section .text of clang 15.0.6 asks for whole words, although the functions in it do not. In a section
            # of its own a function can begin at 2, and there it has to be the same code.
            _, objects = compile_one(spec, other, ("-ffunction-sections",))
            folder, sections = other, ".text.*"
            assert linked(objects, spec["function"], 0, folder, sections) == found[0]
        found.append(linked(objects, spec["function"], 2, folder, sections))
        code, sizes = zip(*found)
        assert len(set(sizes)) == 1 and tuple(c.entry % 4 for c in code) == programs.STARTS
        return spec, object_hash, dict(zip(programs.STARTS, code)), sizes[0]


def group_of(variant):
    return "corpus" if variant == "plain" else "repair" if variant in REPAIRS else "barrier"


def corpus_programs():
    wanted = [s for s in matrix.rq2_specs() + matrix.rq3_specs()
              if s["profile"] == PROFILE and s["variant"] in VARIANTS]
    wanted += [s | {"variant": repair} for repair in REPAIRS for s in matrix.rq2_specs()
               if s["profile"] == PROFILE and s["function"] == "ct_add128"]
    published = recorded_hashes()
    found = {}
    with ProcessPoolExecutor(2) as pool:
        for spec, object_hash, code, size in pool.map(build_one, wanted, chunksize=8):
            key = spec["function"], spec["compiler"], spec["level"], spec["variant"]
            if spec["variant"] not in REPAIRS and published[key] != object_hash:
                raise SystemExit(f"{key}: the object file differs from the published one")
            same = found.setdefault((spec["function"], group_of(spec["variant"]), code[0]), {
                "builds": [], "objects": set(), "code": {}, "size": size})
            assert all(same["code"].get(start, c) == c for start, c in code.items())
            same["code"].update(code)
            same["builds"].append(programs.Build(COMPILER_NAMES[spec["compiler"]], spec["level"], spec["variant"]))
            same["objects"].add(object_hash)
    out = []
    for (function, group, _), same in found.items():
        first = same["builds"][0]
        variant = "" if group == "corpus" else f"+{first.variant}"
        out.append(programs.Program(
            name=f"{function}{variant}.{first.compiler}{first.level}", function=function, group=group,
            builds=tuple(same["builds"]), objects=tuple(sorted(same["objects"])), size=same["size"],
            code=same["code"]))
    return out


def code_with_bits(spec):
    """The code of one build at start 0, if the compiler may use the instructions for bits."""
    with tempfile.TemporaryDirectory() as folder:
        _, objects = compile_one(spec, folder, (WITH_BITS,))
        return linked(objects, spec["function"], 0, folder)[0]


def compare_with_bits(branching):
    """How many builds that branch on a secret there are, or how many others, and the compiler of each one that is
    other code with these instructions."""
    code = {(c.program.function, build.compiler, build.level): c.program.code[0]
            for c in measure.cells_of("corpus") if c.start == 0 and (len(c.paths) > 1) == branching
            for build in c.program.builds}
    specs = {(s["function"], COMPILER_NAMES[s["compiler"]], s["level"]): s for s in matrix.rq2_specs()
             if s["profile"] == PROFILE and s["variant"] == "plain"}
    with ProcessPoolExecutor(2) as pool:
        found = pool.map(code_with_bits, (specs[key] for key in code))
        return len(code), [compiler for (_, compiler, _), a, b in zip(code, code.values(), found) if a != b]


def encode(element, values):
    size = ELEMENT_SIZE[element]
    return b"".join((v & (1 << 8 * size) - 1).to_bytes(size, "little") for v in values)


def corpus_functions():
    """The inputs of constant-time-mcu, then those of ctcycles/extra_inputs.py."""
    out = []
    for f in functions.TIER_A:
        cases = [("i", v) for v in inputs.generate(f)] + extra_inputs.EXTRA.get(f.name, [])
        rows = []
        for number, (note, values) in enumerate(cases):
            expected = f.reference(values)
            arguments, fill, want = [], [], []
            for p in f.params:
                if p.kind != "buf":
                    arguments.append(values[p.name] & 0xFFFFFFFF)
                    continue
                address = layout.BUFFER_BASE + layout.BUFFER_STEP * len(fill)
                before = encode(p.elem, values[p.name])
                arguments.append(address)
                fill.append((address, before))
                want.append((address, encode(p.elem, expected[p.name]) if p.name in expected else before))
            result = expected.get("ret")
            rows.append(programs.Input(
                name=f"{note}{number}", arguments=tuple(arguments), fill=tuple(fill), want=tuple(want),
                result=None if result is None else result & 0xFFFFFFFF))
        buffers = [p for p in f.params if p.kind == "buf"]
        out.append(programs.Function(
            name=f.name, inputs=tuple(rows),
            secret_arguments=tuple(k for k, p in enumerate(f.params) if p.kind != "buf" and p.role == "secret"),
            secret_buffers=tuple(k for k, p in enumerate(buffers) if p.role == "secret")))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with the committed files, write nothing")
    check = parser.parse_args().check
    texts = {programs.FOLDER / "corpus.json": programs.dump_programs(corpus_programs()),
             programs.FOLDER / "corpus_inputs.json": programs.dump_functions(corpus_functions())}
    for path, text in texts.items():
        if not check:
            path.write_text(text)
        elif path.read_text() != text:
            raise SystemExit(f"{path.name} differs from the rebuilt one")
        print(f"{path.name}: {'identical' if check else 'written'}")
    for branching, expected in (True, set()), (False, set(COMPILER_NAMES.values())):
        builds, changed = compare_with_bits(branching)
        print(f"{WITH_BITS} changes {len(changed)} of the {builds} builds that {'' if branching else 'do not '}branch on a secret")
        if set(changed) != expected:
            raise SystemExit("docs/method.md says that no build with such a branch changes, and some others of every compiler do")


if __name__ == "__main__":
    main()
