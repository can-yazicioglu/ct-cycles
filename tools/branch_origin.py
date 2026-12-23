#!/usr/bin/env python3
"""Where the branch of ct_add128 comes from, and why no value barrier reaches it.

For ct_add128 as the corpus has it, with a barrier, and as repairs/ writes it, this counts the
decisions in the optimised intermediate code of the compiler and the conditional branches in the
machine code. A barrier in the source works on the intermediate code. A branch that is missing
there and present in the machine code was made later, when the compiler chose the instructions.
Writes results/origin.tsv. A function with a decision that every optimiser keeps shows first that
the count can find one.

Usage: third_party/constant-time-mcu/.venv/bin/python tools/branch_origin.py [--check]
"""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import make_corpus as corpus
from ctcycles import isa, programs
from ctmcu import cell, profiles, toolchains

OUTPUT = programs.ROOT / "results/origin.tsv"
PROFILE = profiles.PROFILES[corpus.PROFILE]
DECISION = re.compile(r"^\s*(?:br i1|switch) |= select |= .*\bcall .*@llvm\.[su](?:min|max)\.", re.M)
SOURCE = corpus.CORPUS / "corpus/tierA/a13_add128.c"
LEVELS = ("-O1", "-O2", "-O3", "-Os", "-Oz")
ONE_DECISION = "unsigned smaller(unsigned a, unsigned b) { return a < b ? a : b; }\n"


def decisions_in_intermediate_code(source, compiler, level, defines=()):
    flags = toolchains.cell_flags(PROFILE, level, ()) + [f"-D{d}" for d in defines]
    text = subprocess.run([toolchains.compiler_path(compiler), *flags, "-S", "-emit-llvm", source, "-o", "-"],
                          check=True, capture_output=True, text=True, env=toolchains.tool_env()).stdout
    return len(DECISION.findall(text))


def check_the_count():
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "smaller.c"
        source.write_text(ONE_DECISION)
        for compiler in corpus.COMPILER_NAMES:
            for level in LEVELS:
                if decisions_in_intermediate_code(source, compiler, level) != 1:
                    raise SystemExit(f"no decision found where there is one: {compiler} {level}")


def branches_in_machine_code(program):
    code = next(iter(program.code.values()))
    address, data = next((a, d) for a, d in code.segments if a <= code.entry < a + len(d))
    at, end, count = code.entry, code.entry + program.size, 0
    while at < end:
        instruction = isa.decode(int.from_bytes(data[at - address:at - address + 4].ljust(4, b"\0"), "little"), at)
        count += instruction.kind == "branch"
        at = instruction.end
    return count


def table():
    built = {b: p for p in programs.load_programs("corpus") if p.function == "ct_add128" for b in p.builds}
    sources = {"plain": (SOURCE, ()), "asm_barrier": (SOURCE, cell.VARIANT_DEFINES["asm_barrier"])}
    sources |= {name: (path, ()) for name, path in corpus.REPAIRS.items()}
    rows = [("variant", "compiler", "level", "decisions in intermediate code", "branches in machine code")]
    for variant, (source, defines) in sources.items():
        for compiler, short in corpus.COMPILER_NAMES.items():
            for level in LEVELS:
                rows.append((variant, short, level, decisions_in_intermediate_code(source, compiler, level, defines),
                             branches_in_machine_code(built[programs.Build(short, level, variant)])))
    return "\n".join("\t".join(map(str, row)) for row in rows) + "\n"


def main():
    check_the_count()
    text = table()
    if "--check" not in sys.argv:
        OUTPUT.write_text(text)
    elif OUTPUT.read_text() != text:
        raise SystemExit(f"{OUTPUT.name} differs from the rebuilt one")
    print(f"{OUTPUT.name}: {'identical' if '--check' in sys.argv else 'written'}")


if __name__ == "__main__":
    main()
