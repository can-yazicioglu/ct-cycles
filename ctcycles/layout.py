"""The address map of the simulated system, read from bench/layout.h, which the bench uses, too."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_DEFINE = re.compile(r"^#define (\w+)\s+(0x[0-9a-fA-F]+|\d+)", re.M)
_defines = {name: int(value, 0)
            for name, value in _DEFINE.findall((ROOT / "bench" / "layout.h").read_text())}

RAM_BASE = _defines["RAM_BASE"]
RAM_SIZE = _defines["RAM_SIZE"]
CODE_BASE = _defines["CODE_BASE"]
HELPER_BASE = _defines["HELPER_BASE"]
DATA_BASE = _defines["DATA_BASE"]
BUFFER_BASE = _defines["BUFFER_BASE"]
STACK_TOP = _defines["STACK_TOP"]

BUFFER_STEP = 0x100  # distance between two buffers of one call
