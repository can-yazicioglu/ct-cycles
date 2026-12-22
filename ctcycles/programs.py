"""The programs under test and their inputs, stored as data so that measuring needs no compiler."""
import json
from pathlib import Path
from typing import NamedTuple

from . import layout

ROOT = layout.ROOT
FOLDER = ROOT / "programs"

STARTS = (0, 2)  # where the code begins, modulo 4: compressed code may start at either


class Code(NamedTuple):
    entry: int
    segments: tuple  # of (address, bytes)


class Build(NamedTuple):
    compiler: str
    level: str
    variant: str


class Program(NamedTuple):
    """One distinct machine code. Several builds can give the same one."""
    name: str
    function: str    # the inputs of this function apply
    group: str
    builds: tuple    # of Build
    objects: tuple   # SHA-256 of the object files that hold this code
    size: int        # of the function, in bytes
    code: dict       # start to Code


class Input(NamedTuple):
    name: str
    arguments: tuple
    fill: tuple      # of (address, bytes), written before the call
    want: tuple      # of (address, bytes), expected after the call
    result: int      # expected in a0, or None


class Function(NamedTuple):
    """What a program is called with. All inputs of a function agree in everything public."""
    name: str
    secret_arguments: tuple  # positions of the arguments that are secret
    secret_buffers: tuple    # positions in Input.fill of the buffers whose content is secret
    inputs: tuple


def _segments_to_json(segments):
    return [[f"{address:x}", data.hex()] for address, data in segments]


def _segments_from_json(rows):
    return tuple((int(address, 16), bytes.fromhex(data)) for address, data in rows)


def _dump(rows):
    """JSON with one entry per line, so that a change shows as a change of one line."""
    return "[\n" + ",\n".join(json.dumps(row, separators=(",", ":")) for row in rows) + "\n]\n"


def dump_programs(programs):
    return _dump([{
        "name": p.name, "function": p.function, "group": p.group, "size": p.size,
        "builds": [" ".join(b) for b in p.builds], "objects": list(p.objects),
        "code": {str(start): [f"{c.entry:x}", _segments_to_json(c.segments)] for start, c in p.code.items()},
    } for p in programs])


def load_programs(name):
    rows = json.loads((FOLDER / f"{name}.json").read_text())
    return [Program(
        name=r["name"], function=r["function"], group=r["group"], size=r["size"],
        builds=tuple(Build(*b.split(" ")) for b in r["builds"]), objects=tuple(r["objects"]),
        code={int(start): Code(int(entry, 16), _segments_from_json(segments))
              for start, (entry, segments) in r["code"].items()}) for r in rows]


def dump_functions(functions):
    parts = []
    for f in functions:
        head = {"function": f.name, "secret_arguments": f.secret_arguments, "secret_buffers": f.secret_buffers}
        rows = [{
            "name": i.name, "arguments": [f"{a:x}" for a in i.arguments],
            "fill": _segments_to_json(i.fill), "want": _segments_to_json(i.want),
            "result": None if i.result is None else f"{i.result:x}",
        } for i in f.inputs]
        parts.append(json.dumps(head)[:-1] + ', "inputs": ' + _dump(rows).rstrip("\n") + "}")
    return "[\n" + ",\n".join(parts) + "\n]\n"


def load_functions(name):
    out = {}
    for f in json.loads((FOLDER / f"{name}.json").read_text()):
        out[f["function"]] = Function(
            name=f["function"], secret_arguments=tuple(f["secret_arguments"]),
            secret_buffers=tuple(f["secret_buffers"]),
            inputs=tuple(Input(
                name=r["name"], arguments=tuple(int(a, 16) for a in r["arguments"]),
                fill=_segments_from_json(r["fill"]), want=_segments_from_json(r["want"]),
                result=None if r["result"] is None else int(r["result"], 16)) for r in f["inputs"]))
    return out


def load_group(group):
    """The programs of a group, and the functions that they can belong to."""
    if group in ("corpus", "barrier", "repair"):
        listing, functions = load_programs("corpus"), load_functions("corpus_inputs")
    else:
        from . import assembly
        listing, functions = load_programs("assembly"), assembly.functions()
    return [p for p in listing if p.group == group], functions


GROUPS = ("corpus", "barrier", "repair", "cost", "sweep", "arms", "random", "control", "operand")
