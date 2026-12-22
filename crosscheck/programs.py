"""The programs, their inputs and the outputs that they must produce."""

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Input:
    name: str
    arguments: tuple  # a0 to a3
    fill: tuple  # (address, bytes) written before a call
    want: tuple  # (address, bytes) that memory must hold after a call
    result: int | None  # a0 after a call, None if the function returns nothing


@dataclass(frozen=True)
class Cell:
    """One program at one start address."""

    program: str
    start: int  # entry address modulo 4
    function: str
    entry: int
    segments: tuple  # (address, bytes)
    inputs: tuple


def _blocks(pairs):
    return tuple((int(address, 16), bytes.fromhex(data)) for address, data in pairs)


def _input(item):
    arguments = [int(value, 16) for value in item["arguments"]]
    result = item["result"]
    return Input(
        name=item["name"],
        arguments=tuple(arguments + [0] * (4 - len(arguments))),
        fill=_blocks(item["fill"]),
        want=_blocks(item["want"]),
        result=None if result is None else int(result, 16),
    )


# These programs take a secret, the address of a buffer and two numbers. They come without expected
# outputs, so the interpreter supplies them.
ASSEMBLY = {"arms": range(2), "random": range(4)}  # group to the values of the secret
BUFFER = 0x00130000


def _assembly_inputs(secrets):
    return tuple(Input(name=f"i{secret}", arguments=(secret, BUFFER, 5, 7),
                       fill=((BUFFER, bytes(range(16))),), want=(), result=None) for secret in secrets)


def load_cells(folder, group):
    """Reads all cells of one group of programs, sorted by program and start."""
    folder = Path(folder)
    inputs = {
        item["function"]: tuple(_input(entry) for entry in item["inputs"])
        for item in json.loads((folder / "corpus_inputs.json").read_text())
    } | {name: _assembly_inputs(secrets) for name, secrets in ASSEMBLY.items()}
    cells = []
    for item in json.loads((folder / ("assembly.json" if group in ASSEMBLY else "corpus.json")).read_text()):
        if item["group"] != group:
            continue
        for start, (entry, segments) in item["code"].items():
            cell = Cell(
                program=item["name"],
                start=int(start),
                function=item["function"],
                entry=int(entry, 16),
                segments=_blocks(segments),
                inputs=inputs[item["function"]],
            )
            if cell.entry % 4 != cell.start:
                raise ValueError(f"{cell.program}: entry address does not match its start")
            cells.append(cell)
    return sorted(cells, key=lambda cell: (cell.program, cell.start))
