"""Cuts the evaluation function of a CXXRTL model into parts.

CXXRTL writes the logic of a whole design into one function. For a core that is a function of tens
of thousands of lines, and the time that a compiler needs grows much faster than this number. The
parts hold the same statements in the same order. Only the place of the temporary values changes:
one that is used in several parts becomes a member of the model.
"""

import re
from pathlib import Path

NAME = re.compile(r"[A-Za-z_]\w*")
LOCAL = re.compile(r"\tvalue<\d+> (\w+);\n")
EDGE = re.compile(r"\tbool ((?:posedge|negedge)_\w+) = this->\1\(\);\n")


def _is_comment(line):
    return line.lstrip().startswith("//")


def _statements(lines):
    """Groups lines into statements. A comment at the outer level precedes each of them."""
    group = []
    for line in lines:
        if line.startswith("\t//"):
            if group:
                yield group
            group = []
        elif not _is_comment(line):
            group.append(line)
    if group:
        yield group


def split_model(source, header, part_size=100_000):
    """Splits a model in place and returns the paths of all C++ files that now belong to it.

    A part ends when its text exceeds part_size characters.
    """
    source, header = Path(source), Path(header)
    lines = source.read_text().splitlines(keepends=True)

    first = next(i for i, line in enumerate(lines) if "::eval(performer *performer) {" in line)
    last = next(i for i in range(first, len(lines)) if lines[i] == "}\n")
    model = re.match(r"bool (\w+)::eval", lines[first]).group(1)

    # The head of the function declares the clock edges and the temporary values.
    edges, local_values, body = [], {}, []
    frame = (lines[first + 1], lines[last - 1])
    if frame != ("\tbool converged = true;\n", "\treturn converged;\n"):
        raise ValueError("the evaluation needs more than one pass")
    for line in lines[first + 2:last - 1]:
        if match := EDGE.fullmatch(line):
            edges.append(match.group(1))
        elif match := LOCAL.fullmatch(line):
            local_values[match.group(1)] = line
        else:
            body.append(line)

    parts, size = [[]], 0
    for statement in _statements(body):
        if size > part_size:
            parts.append([])
            size = 0
        parts[-1].extend(statement)
        size += sum(map(len, statement))

    used_in = {name: set() for name in local_values}
    for number, part in enumerate(parts):
        names = {name for line in part for name in NAME.findall(line)}
        if names & {"converged", "performer", "return"}:
            raise ValueError("a statement depends on the frame of the evaluation function")
        for name in names & used_in.keys():
            used_in[name].add(number)

    parameters = ", ".join(f"bool {edge}" for edge in edges)
    paths = []
    for number, part in enumerate(parts):
        path = source.with_name(f"{source.stem}_{number:02}.cc")
        private = [local_values[name] for name, users in used_in.items() if users == {number}]
        path.write_text("".join([
            f'#include "{header.name}"\n\n',
            "using namespace cxxrtl_yosys;\n\nnamespace cxxrtl_design {\n\n",
            f"void {model}::eval_{number}({parameters}) {{\n", *private, *part, "}\n\n",
            "}  // namespace cxxrtl_design\n",
        ]))
        paths.append(path)

    lines[first + 2:last - 1] = [
        *(f"\tbool {edge} = this->{edge}();\n" for edge in edges),
        *(f"\teval_{number}({', '.join(edges)});\n" for number in range(len(parts))),
    ]
    source.write_text("".join(lines))

    shared = [local_values[name] for name, users in used_in.items() if len(users) > 1]
    methods = [f"\tvoid eval_{number}({parameters});\n" for number in range(len(parts))]
    declaration = "\tbool eval(performer *performer = nullptr) override;\n"
    text = header.read_text()
    if text.count(declaration) != 1:
        raise ValueError("the header does not have the expected form")
    header.write_text(text.replace(declaration, declaration + "".join(methods + shared)))
    return [source, *paths]
