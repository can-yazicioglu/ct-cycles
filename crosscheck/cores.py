"""The two cores: their sources, their configuration and their timing mode."""

import re
from dataclasses import dataclass, replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = ROOT / "build/crosscheck"


@dataclass(frozen=True, eq=False)  # a core equals only itself, so it can be a key
class Core:
    name: str
    source: str  # name of the entry in sources.json
    adapter: str  # C++ file that knows the pins, also the stem of the model files
    top: str
    sources: tuple  # files of the core that are always read, the one with the top module first
    libraries: tuple  # folders in which missing modules and packages are looked up
    includes: tuple
    own_sources: tuple  # files of this folder
    configuration: tuple  # file and entry that hold the parameters, empty for the defaults
    patches: tuple  # (file, old text, new text)
    passes: tuple  # Yosys passes between reading and writing
    mode_register: int
    mode_values: dict  # value to write per mode
    mode_mask: int  # bits of the register that must read back as written
    cache_bit: int = 0  # bit of the register that switches the instruction cache on, 0 without a cache
    simulator: str = ""  # name of the core that shares its simulator, empty if it has its own

    @property
    def folder(self):
        return BUILD / (self.simulator or self.name)


IBEX = Core(
    name="ibex-opentitan",
    source="ibex",
    adapter="ibex",
    top="ibex_top",
    sources=("rtl/ibex_top.sv",),
    libraries=(
        "rtl",
        "vendor/lowrisc_ip/ip/prim/rtl",
        "vendor/lowrisc_ip/ip/prim_generic/rtl",
        "vendor/pulp_common_cells/rtl",
    ),
    includes=("vendor/lowrisc_ip/ip/prim/rtl", "vendor/lowrisc_ip/dv/sv/dv_utils"),
    own_sources=("rtl/prim_clock_gating.sv",),
    configuration=("ibex_configs.yaml", "opentitan"),
    patches=(),
    passes=("opt", "splitnets -driver", "opt_clean"),
    # cpuctrlsts: bit 0 is the instruction cache, bit 1 the timing mode. Bit 8 is a status bit that
    # tells whether the cache has a scrambling key.
    mode_register=0x7C0,
    mode_values={"off": 0x0, "on": 0x2},
    mode_mask=0xFFFFFEFF,
    cache_bit=0x1,
)

CV32E40S = Core(
    name="cv32e40s",
    source="cv32e40s",
    adapter="cv32e40s",
    top="cv32e40s_core",
    sources=("rtl/cv32e40s_core.sv", "bhv/cv32e40s_sim_sffr.sv", "bhv/cv32e40s_sim_sffs.sv"),
    libraries=("rtl", "rtl/include"),
    includes=("rtl/include",),
    own_sources=("rtl/cv32e40s_clock_gate.sv",),
    configuration=(),
    # A hardened control register is loaded through a gated clock. The model only knows edges of its
    # input clock, so the register gets an enable instead, which has the same effect.
    patches=(
        (
            "rtl/cv32e40s_csr.sv",
            "assign rdata_d    =  wr_data_i;",
            "assign rdata_d    = wr_en_i ?  wr_data_i : rdata_q;",
        ),
        (
            "rtl/cv32e40s_csr.sv",
            "assign shadow_d   = ~wr_data_i;",
            "assign shadow_d   = wr_en_i ? ~wr_data_i : shadow_q;",
        ),
    ),
    passes=("opt", "splitcells", "splitnets -driver", "opt_clean"),
    # cpuctrl: bit 0 is the timing mode. The other bits keep their values after a reset, which turn
    # on the checks of the program counter (bit 3) and of the buses (bit 4).
    mode_register=0xBF0,
    mode_values={"off": 0x18, "on": 0x19},
    mode_mask=0xFFFFFFFF,
)

# Without the checks of the program counter. With the mode off and fast memory they add a cycle to a
# branch that is not taken, unless a jump right after it has to wait for a loaded register anyway.
CV32E40S_UNHARDENED_PC = replace(CV32E40S, name="cv32e40s-unhardened-pc", simulator="cv32e40s",
                                 mode_values={"off": 0x10, "on": 0x11})

CORES = (IBEX, CV32E40S)


def read_configuration(path, entry):
    """Returns the parameters of one entry of ibex_configs.yaml.

    The file only uses one form: a name at the start of a line, then indented pairs.
    """
    parameters = {}
    current = None
    for line in Path(path).read_text().splitlines():
        line = line.split("#")[0].rstrip()
        if match := re.fullmatch(r"(\w[\w-]*):", line):
            current = match.group(1)
        elif match := re.fullmatch(r'\s+(\w+)\s*:\s*"?([\w:]+)"?', line):
            if current == entry:
                parameters[match.group(1)] = match.group(2)
        elif line:
            raise ValueError(f"{path}: cannot read the line {line!r}")
    if not parameters:
        raise ValueError(f"{path}: no entry {entry}")
    return parameters
