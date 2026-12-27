"""The simulated cores: which source at which commit, in which configuration, with which mode."""
import fcntl
import json
import re
import shutil
import subprocess
from functools import cache
from typing import NamedTuple

from . import layout

ROOT = layout.ROOT
THIRD_PARTY = ROOT / "third_party"
BUILD = ROOT / "build"
IBEX = THIRD_PARTY / "ibex"
CV32E40S = THIRD_PARTY / "cv32e40s"
HAZARD3 = THIRD_PARTY / "hazard3"


class Model(NamedTuple):
    """One simulator: a core in one configuration behind the common port."""
    source: str          # the name in config/sources.json
    port: str            # the file in rtl/
    guest: str           # which build of bench/runner.S runs on it
    configuration: object  # the generated header: its name and a function that returns its text, or None
    arguments: tuple     # files and options for Verilator


def ibex_configuration(name):
    """The parameters of a named entry of ibex_configs.yaml, in the words of that file."""
    text = (IBEX / "ibex_configs.yaml").read_text()
    entry = re.search(rf"^{re.escape(name)}:\n((?:  .*\n)+)", text, re.M).group(1)
    pairs = re.findall(r'^  (\w+)\s*: "?([\w:]+)"?', entry, re.M)
    return "`define IBEX_CONFIG " + ", ".join(f".{k}({v})" for k, v in pairs) + "\n"


def hazard3_configuration(header):
    """The parameters of one of Hazard3's own configuration headers, or its parameter defaults."""
    if header is None:
        return "`define HAZARD3_CONFIG\n"
    text = (HAZARD3 / "test/sim/tb_common/hdl" / header).read_text()
    pairs = re.findall(r"^localparam (\w+)\s*= (.*);", text, re.M)
    given_by_the_port = ("RESET_VECTOR", "MTVEC_INIT")
    return "`define HAZARD3_CONFIG " + " ".join(
        f".{k}({v})," for k, v in pairs if k not in given_by_the_port and "{" not in v) + "\n"


def _ibex(name):
    prim, generic = (IBEX / "vendor/lowrisc_ip/ip" / d / "rtl" for d in ("prim", "prim_generic"))
    packages = [IBEX / "rtl/ibex_pkg.sv", IBEX / "rtl/ibex_cheriot_pkg.sv"] + [
        prim / f"prim_{p}_pkg.sv" for p in ("secded", "util", "mubi", "cipher", "count")] + [
        generic / "prim_ram_1p_pkg.sv"]
    return Model("ibex", "core_port_ibex.sv", "ibex", ("ibex_config.svh", lambda: ibex_configuration(name)), (
        "-DRVFI", "--unroll-count", "72", f"+incdir+{prim}", f"+incdir+{IBEX / 'rtl'}",
        f"+incdir+{IBEX / 'vendor/lowrisc_ip/dv/sv/dv_utils'}", "+libext+.sv",
        "-y", IBEX / "rtl", "-y", prim, "-y", generic, "-y", IBEX / "vendor/pulp_common_cells/rtl", *packages))


def _cv32e40s():
    return Model("cv32e40s", "core_port_cv32e40s.sv", "cv32e40s", None, (
        "-DCOREV_ASSERT_OFF", f"+incdir+{CV32E40S / 'rtl/include'}", "+libext+.sv", "-y", CV32E40S / "rtl",
        ROOT / "rtl/cv32e40s.vlt", CV32E40S / "rtl/include/cv32e40s_pkg.sv",
        *(CV32E40S / f"bhv/cv32e40s_sim_{cell}.sv" for cell in ("sffr", "sffs", "clock_gate"))))


def _hazard3(header):
    return Model("hazard3", "core_port_hazard3.sv", "plain",
                 ("hazard3_config.svh", lambda: hazard3_configuration(header)), (
                     "-DHAZARD3_RVFI_STANDALONE", f"+incdir+{HAZARD3 / 'hdl'}", "+libext+.v",
                     "-y", HAZARD3 / "hdl", "-y", HAZARD3 / "hdl/arith"))


MODELS = {
    "ibex-small": _ibex("small"),
    "ibex-opentitan": _ibex("opentitan"),
    "cv32e40s": _cv32e40s(),
    "hazard3-default": _hazard3("config_default.vh"),
    "hazard3-parameters": _hazard3(None),
}


class Target(NamedTuple):
    """A model and how it is measured."""
    model: str
    modes: dict          # name of the mode to the value written to the control register
    reads_back: int = 0  # bits that the register shows in addition
    calls: int = 2  # calls with the same input in one run, so many that the last two take the same time
    warm_up: int = 0  # at least so many calls in front of these, in which every path has its turn, see measure.runs_of
    misaligned_loads: bool = True  # False where the core raises an exception instead
    overlap: int = 0  # so many fetches can be on their way at once, 0 for one after the other
    data_wait: int = 0  # extra cycles for every load and store
    waits: tuple = (0, 1, 2, 3)  # the numbers of extra cycles for every instruction fetch that are measured
    only: tuple = ()  # the groups of programs that are measured, all of them if empty


TARGETS = {
    # No timing mode. If the bit is written, it reads back as zero.
    "ibex-small": Target("ibex-small", {"none": 0}),
    # Bit 1 is the timing mode. Bit 0 is the instruction cache, which is off. Bit 8 says that it has a key.
    "ibex-opentitan": Target("ibex-opentitan", {"off": 0b00, "on": 0b10}, reads_back=0x100),
    # With the cache on. After reset it first clears its 256 pairs of lines, one in every cycle, so at least 40 calls come first.
    # With three extra cycles per fetch and more, a count can also depend on the code in front of the call.
    "ibex-opentitan-warm-cache": Target("ibex-opentitan", {"off": 0b01, "on": 0b11}, reads_back=0x100, warm_up=40,
                                        waits=(0, 1, 2), only=("corpus",)),
    # With up to three extra cycles per fetch, room for eight means that the memory accepts one in every cycle.
    "ibex-opentitan-overlap": Target("ibex-opentitan", {"off": 0b00, "on": 0b10}, reads_back=0x100, overlap=8,
                                     only=("corpus",)),
    "ibex-opentitan-slow-data": Target("ibex-opentitan", {"off": 0b00, "on": 0b10}, reads_back=0x100, data_wait=1,
                                       only=("corpus",)),
    # Bit 0 is the timing mode, bit 3 PC hardening, bit 4 integrity checks. All three are on after reset.
    "cv32e40s": Target("cv32e40s", {"off": 0x18, "on": 0x19}),
    "cv32e40s-unhardened-pc": Target("cv32e40s", {"off": 0x10, "on": 0x11}),
    # No control register for such a mode.
    "hazard3-default": Target("hazard3-default", {"none": 0}, calls=3, misaligned_loads=False),
    "hazard3-parameters": Target("hazard3-parameters", {"none": 0}, misaligned_loads=False),
}


def verilator_command(name, folder):
    model = MODELS[name]
    return ["verilator", "--cc", "--exe", "--build", "-j", "0", "-O3", "--x-assign", "unique",
            "--x-initial", "unique", "-Wno-fatal", "-Wno-lint", "-Wno-style", "--top-module", "core_port",
            "--Mdir", str(folder / "model"), f"+incdir+{folder}", *map(str, model.arguments),
            str(ROOT / "rtl" / model.port), str(ROOT / "bench/bench.cpp"),
            "-CFLAGS", f"-I{ROOT / 'bench'} -O2 -std=c++17", "-o", str(folder / "bench")]


@cache
def check_source(name, commit):
    """Every result belongs to the pinned source code of a core, so no other one is used."""
    folder = THIRD_PARTY / name
    if not folder.exists():
        raise SystemExit(f"The source code of {name} is missing. Run: make cores")
    found = [subprocess.run(["git", "--no-optional-locks", "-C", str(folder), *command], capture_output=True, text=True).stdout
             for command in (["rev-parse", "HEAD"], ["status", "--porcelain"])]
    if [text.strip() for text in found] != [commit, ""]:
        raise SystemExit(f"third_party/{name} is not an unchanged check-out of commit {commit}")


def build(name):
    """Build the simulator of one model unless it is up to date. Returns the path of the program."""
    BUILD.mkdir(exist_ok=True)
    with (BUILD / f"{name}.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # another command that needs this simulator waits here until it is built
        return build_alone(name)


def build_alone(name):
    folder = BUILD / name
    model = MODELS[name]
    pin = json.loads((ROOT / "config/sources.json").read_text())[model.source]["commit"]
    check_source(model.source, pin)
    folder.mkdir(parents=True, exist_ok=True)
    configuration = ""
    if model.configuration:
        header, write = model.configuration
        configuration = write()
        (folder / header).write_text(configuration)
    command = verilator_command(name, folder)
    own = [ROOT / "rtl" / model.port, ROOT / "bench/bench.cpp", ROOT / "bench/layout.h", ROOT / "rtl/cv32e40s.vlt"]
    # Without the place of this repository, so that a copy of it can use the same models.
    stamp = json.dumps([[part.replace(str(ROOT), "") for part in command], configuration, pin,
                        *(p.read_text() for p in own)])
    stamp_file = folder / "stamp.json"
    if (folder / "bench").exists() and stamp_file.exists() and stamp_file.read_text() == stamp:
        return folder / "bench"
    if re.search(r"\s", str(ROOT)):
        raise SystemExit(f"Verilator cannot build in a folder with a space in its path: {ROOT}")
    if not shutil.which("verilator"):
        raise SystemExit("verilator is missing (on Ubuntu 24.04: apt-get install verilator g++ make)")
    print(f"building {name}, which takes up to a minute", flush=True)
    done = subprocess.run(command, capture_output=True, text=True, cwd=ROOT)
    if done.returncode:
        raise SystemExit(done.stdout[-3000:] + done.stderr[-3000:])
    stamp_file.write_text(stamp)
    return folder / "bench"
