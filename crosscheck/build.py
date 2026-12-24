#!/usr/bin/env python3
"""Builds one simulator and one start-up program per core.

Yosys reads the SystemVerilog sources and writes a C++ model with its CXXRTL back end. Clang
compiles the model together with the test bench and assembles the start-up program. The sources of
the cores are only read, a patched file is a copy in the build folder.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yowasp_yosys

from cores import CORES, HERE, ROOT, read_configuration
from split_model import split_model

# The Python package yowasp-yosys holds Yosys and the C++ headers that a CXXRTL model needs.
START_YOSYS = "import sys, yowasp_yosys as yosys; sys.exit(yosys.run_yosys(sys.argv[1:]))"
YOSYS = (sys.executable, "-c", START_YOSYS)
RUNTIME = Path(yowasp_yosys.__file__).resolve().parent / "share/include/backends/cxxrtl/runtime"

COMPILER = ("clang++", "-std=c++17", "-O2")
ASSEMBLER = ("clang", "--target=riscv32-unknown-elf", "-march=rv32imc_zicsr", "-mno-relax")


def run(command, log=None):
    """Runs a command. What it prints is kept if a file is named."""
    result = subprocess.run([str(part) for part in command], capture_output=True, text=True)
    if log:
        log.write_text(result.stdout + result.stderr)
    if result.returncode:
        raise SystemExit(f"{command[0]} failed:\n{(result.stdout + result.stderr)[-4000:]}")
    return result.stdout


def check_commit(core, tree, sources):
    """Makes sure that the sources are the ones that the results belong to."""
    wanted = sources[core.source]["commit"]
    found = run(["git", "-C", tree, "rev-parse", "HEAD"]).strip()
    changes = run(["git", "--no-optional-locks", "-C", tree, "status", "--porcelain"])
    if found != wanted or changes:
        raise SystemExit(f"{tree} is not an unchanged checkout of {wanted}")


def patched_files(core, tree, folder):
    """Copies the files that need a patch and returns the copies."""
    texts = {}
    for name, old, new in core.patches:
        text = texts.get(name) or (tree / name).read_text()
        if text.count(old) != 1:
            raise SystemExit(f"{name}: the text to patch must occur once: {old}")
        texts[name] = text.replace(old, new)
    copies = []
    for name, text in texts.items():
        copy = folder / Path(name).name
        copy.write_text(text)
        copies.append(copy)
    return copies


def configuration(core, tree):
    """Returns the parameters for the top module, all others keep their defaults."""
    if not core.configuration:
        return {}
    file, entry = core.configuration
    parameters = read_configuration(tree / file, entry)
    # Yosys ignores a parameter that the module does not have, so the names are checked here.
    top = (tree / core.sources[0]).read_text()
    for name in parameters:
        if not re.search(rf"^\s*parameter\s[^=\n]*\b{name}\s*=", top, re.MULTILINE):
            raise SystemExit(f"{core.top} has no parameter {name}")
    return parameters


def translate(core, tree, folder):
    """Writes the C++ model of a core and returns the names of its files."""
    model = folder / f"{core.adapter}_model.cc"
    read = [
        "read_slang --threads 1 --std latest --libext .sv",
        f"--top {core.top}",
        *(f"-G {name}={value}" for name, value in configuration(core, tree).items()),
        *(f"-y {tree / name}" for name in core.libraries),
        *(f"-I {tree / name}" for name in core.includes),
        *(str(file) for file in patched_files(core, tree, folder)),
        *(str(HERE / name) for name in core.own_sources),
        *(str(tree / name) for name in core.sources),
    ]
    script = folder / "translate.ys"
    script.write_text("\n".join([
        " ".join(read),
        f"hierarchy -check -top {core.top}",
        *core.passes,
        "check -assert",
        f"write_cxxrtl -header -g0 {model}",
    ]) + "\n")
    run([*YOSYS, "-s", script], folder / "translate.log")
    return split_model(model, model.with_suffix(".h"))


def compile_simulator(core, model_files, folder, jobs):
    """Compiles and links everything for one core."""
    bench = [HERE / f"sim/{name}.cc" for name in ("bench", "jobs", core.adapter)]
    objects = {file: folder / f"{file.stem}.o" for file in [*bench, *model_files]}

    def compile_file(file):
        options = ("-Wall", "-Wextra") if file in bench else ("-w",)
        options += ("-isystem", RUNTIME, "-I", folder)
        run([*COMPILER, *options, "-c", file, "-o", objects[file]])

    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(compile_file, objects))
    run([*COMPILER, *objects.values(), "-o", folder / "simulator"])


def assemble(core, folder):
    """Assembles the start-up program into a flat image."""
    define = f"-DMODE_CSR={core.mode_register:#x}"
    run([*ASSEMBLER, define, "-c", HERE / "start/start.S", "-o", folder / "start.o"])
    run(["llvm-objcopy", "-O", "binary", "-j", ".text", folder / "start.o", folder / "start.bin"])


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--jobs", type=int, default=os.cpu_count(), help="compilers that run at the same time")
    jobs = parser.parse_args().jobs

    sources = json.loads((ROOT / "config/sources.json").read_text())
    missing = [tool for tool in (COMPILER[0], ASSEMBLER[0], "llvm-objcopy") if not shutil.which(tool)]
    if missing:
        raise SystemExit(f"missing: {', '.join(missing)} (on Ubuntu 24.04: apt-get install clang llvm)")
    for core in CORES:
        # Yosys runs in a sandbox that does not follow links, so it gets resolved paths.
        tree = (ROOT / "third_party" / core.source).resolve()
        folder = core.folder.resolve()
        folder.mkdir(parents=True, exist_ok=True)
        check_commit(core, tree, sources)
        print(f"{core.name}: translate", flush=True)
        model_files = translate(core, tree, folder)
        print(f"{core.name}: compile {len(model_files)} files", flush=True)
        compile_simulator(core, model_files, folder, jobs)
        assemble(core, folder)


if __name__ == "__main__":
    main()
