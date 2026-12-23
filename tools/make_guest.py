#!/usr/bin/env python3
"""Assemble bench/runner.S for every kind of core and store it as programs/guest.json.

Needs the clang 18 and lld 18 of Ubuntu 24.04. Usage: python3 tools/make_guest.py [--check]
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ctcycles.elf import Elf  # noqa: E402

# The control register that holds the timing mode.
TIMING_CSR = {"ibex": "0x7c0", "cv32e40s": "0xbf0", "plain": None}


def assemble(csr, folder):
    folder = Path(folder)
    define = [f"-DTIMING_CSR={csr}"] if csr else []
    subprocess.run(["clang-18", "--target=riscv32-unknown-elf", "-march=rv32im_zicsr", "-mabi=ilp32",
                    *define, "-c", ROOT / "bench/runner.S", "-o", folder / "runner.o"], check=True)
    subprocess.run(["ld.lld-18", "-T", ROOT / "bench/runner.ld", folder / "runner.o", "-o", folder / "runner.elf"],
                   check=True)
    return Elf.read(folder / "runner.elf")


def guest(csr):
    with tempfile.TemporaryDirectory() as folder:
        elf = assemble(csr, folder)
    parts, symbols = elf.loaded(), elf.symbols()
    base = min(address for address, _ in parts)
    image = bytearray(max(address + len(data) for address, data in parts) - base)
    for address, data in parts:
        image[address - base:address - base + len(data)] = data
    return {"address": f"{base:x}", "image": image.hex(),
            **{name: f"{symbols[name].address:x}" for name in ("call_site", "return_site")}}


def assembled():
    """The text of guest.json."""
    return json.dumps({name: guest(csr) for name, csr in TIMING_CSR.items()}, indent=1) + "\n"


def main():
    text = assembled()
    path = ROOT / "programs/guest.json"
    if "--check" in sys.argv:
        if path.read_text() != text:
            raise SystemExit("guest.json differs from the assembled one")
    else:
        path.write_text(text)
    print("guest.json:", "identical" if "--check" in sys.argv else "written")


if __name__ == "__main__":
    main()
