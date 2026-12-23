#!/usr/bin/env python3
"""Assemble the programs of ctcycles/assembly.py and store them as programs/assembly.json.

Needs the clang 18 of Ubuntu 24.04. Usage: python3 tools/make_assembly.py [--check]
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ctcycles import assembly, layout, programs  # noqa: E402
from ctcycles.elf import Elf  # noqa: E402


def assemble(bodies):
    """Machine code by name. Every program gets a section of its own in one object file. The code
    has no reference to anything outside, so it is the same at every address."""
    if not shutil.which("clang-18"):
        raise SystemExit("clang-18 is missing (on Ubuntu 24.04: apt-get install clang-18)")
    text = "".join(f'.section .text.{name}, "ax"\n{assembly.source(body)}' for name, body in bodies.items())
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder) / "all.S", Path(folder) / "all.o"
        source.write_text(text)
        subprocess.run(["clang-18", "--target=riscv32-unknown-elf", "-march=rv32imc", "-mabi=ilp32",
                        "-mno-relax", "-c", source, "-o", target], check=True)
        elf = Elf.read(target)
    sections = elf.named_sections()
    return {name: sections[f".text.{name}"] for name in bodies}


def group_of_programs(group, entries):
    """The programs of one group, as they are stored."""
    machine_code = assemble({name: body for name, (_, body) in entries.items()})
    return [programs.Program(
        name=name, function=function, group=group, builds=(), objects=(), size=len(machine_code[name]),
        code={s: programs.Code(layout.CODE_BASE + s, ((layout.CODE_BASE + s, machine_code[name]),))
              for s in assembly.STARTS_OF[group]}) for name, (function, _) in entries.items()]


def assembled():
    """All the programs, and the text of assembly.json."""
    listing = [p for group, make in assembly.GROUPS.items() for p in group_of_programs(group, make())]
    return listing, programs.dump_programs(listing)


def main():
    listing, text = assembled()
    path = programs.FOLDER / "assembly.json"
    if "--check" in sys.argv:
        if path.read_text() != text:
            raise SystemExit("assembly.json differs from the assembled programs")
    else:
        path.write_text(text)
    print("assembly.json:", "identical" if "--check" in sys.argv else f"{len(listing)} programs written")


if __name__ == "__main__":
    main()
