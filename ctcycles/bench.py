"""Run programs on a simulated core and read back the cycle counts."""
import json
import subprocess
from typing import NamedTuple

from . import cores, programs

# Turns of the start-up loop. With a cache, all of its lines are cleared before the first call.
DELAY = 1
DELAY_CACHE = 200


class Call(NamedTuple):
    cycles: int
    instructions: int
    path_hash: str  # over the addresses that the core retired


class Outcome(NamedTuple):
    program: str
    start: int
    input: str
    calls: tuple  # of Call


class BenchFailed(Exception):
    pass


def path_hash(path):
    """The hash that the bench prints, computed from a path of the functional model."""
    value = 0xCBF29CE484222325
    for address in path:
        for shift in (0, 8, 16, 24):
            value = (value ^ (address >> shift & 0xFF)) * 0x100000001B3 & 0xFFFFFFFFFFFFFFFF
    return f"{value:016x}"


def load_guests():
    return json.loads((programs.FOLDER / "guest.json").read_text())


def repeat(inputs, target_name):
    """One run for each of these inputs, in which every call has the same one."""
    return [(case,) * cores.TARGETS[target_name].calls for case in inputs]


def job(guest, cells):
    """The text that the bench reads. A cell is (program, start, runs), and a run holds the input of each of its calls."""
    lines = [f"guest {guest['address']} {guest['image']} {guest['call_site']} {guest['return_site']}"]
    for program, start, runs in cells:
        code = program.code[start]
        lines.append(f"cell {program.name}@{start} {code.entry:x}")
        lines += [f"load {address:x} {data.hex()}" for address, data in code.segments]
        for run_inputs in runs:
            for case in run_inputs:
                arguments = [f"{a:x}" for a in case.arguments] + ["0"] * (4 - len(case.arguments))
                result = "-" if case.result is None else f"{case.result:x}"
                lines.append(f"input {case.name} {' '.join(arguments)} {result}")
                lines += [f"fill {address:x} {data.hex()}" for address, data in case.fill]
                lines += [f"want {address:x} {data.hex()}" for address, data in case.want]
            lines.append("run")
    return "\n".join(lines) + "\n"


def command(target_name, mode, wait, seed=0, trace=False):
    target = cores.TARGETS[target_name]
    delay = DELAY_CACHE if target.modes[mode] & 1 and target.model == "ibex-opentitan" else DELAY
    return [str(cores.build(target.model)), "--mode", hex(target.modes[mode]), "--wait", str(wait),
            "--data-wait", str(target.data_wait), "--delay", str(delay), "--seed", str(seed),
            *(["--overlap"] if target.overlap else []), *(["--trace"] if trace else [])]


def run(target_name, mode, wait, cells, seed=0):
    """Measure cells. Every run has to end well, and the core has to report the mode it was set to."""
    target = cores.TARGETS[target_name]
    guest = load_guests()[cores.MODELS[target.model].guest]
    done = subprocess.run(command(target_name, mode, wait, seed), input=job(guest, cells),
                          capture_output=True, text=True)
    expected_mode = f"{target.modes[mode] | target.reads_back:x}"
    out = []
    for line in done.stdout.splitlines():
        cell, name, mode_read, *calls, verdict = line.split(" ", 5) if "FAILED" in line else line.split(" ")
        if verdict != "ok":
            raise BenchFailed(f"{target_name} {mode} wait {wait}: {line}")
        if mode_read != expected_mode:
            raise BenchFailed(f"{target_name} {mode} wait {wait}: the core reports mode {mode_read}, not {expected_mode}")
        program, start = cell.rsplit("@", 1)
        out.append(Outcome(program, int(start), name, tuple(
            Call(int(c), int(n), h) for c, n, h in (call.split(":") for call in calls))))
    if done.returncode or len(out) != sum(len(runs) for _, _, runs in cells):
        raise BenchFailed(f"{target_name} {mode} wait {wait}: {done.stderr[-500:]}")
    return out
