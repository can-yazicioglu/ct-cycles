#!/usr/bin/env python3
"""Draw the main figure from results/differences.tsv, once for light and once for dark pages.

Every machine code that branches on a secret is one line, from its difference with the mode off to
its difference with the mode on. Codes with the same two differences run side by side, so a bundle
is as thick as it has members.

Usage: python3 tools/make_figure.py [--check]
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = "ibex-opentitan"

# The figure is narrow on purpose, so that its text stays readable on a phone.
WIDTH, HEIGHT = 480, 552
LEFT, RIGHT = 128, 330            # where the lines begin and end
TOP, UNIT = 114, 22               # the height of +12, and of one cycle
LINE, STEP = 1.45, 1.75           # thickness of one line, and distance to the next one
HIGHEST = 12

COLOURS = {
    "light": {"ink": "#191919", "quiet": "#666666", "grid": "#e7e7e7", "zero": "#191919", "rest": "#b4b4b4",
              "exposed": "#f47230", "hidden": "#257de0"},
    "dark": {"ink": "#efefef", "quiet": "#9c9c9c", "grid": "#303030", "zero": "#efefef", "rest": "#6f6f6f",
             "exposed": "#e76624", "hidden": "#338ced"},
}


def height_of(cycles):
    return TOP + (HIGHEST - cycles) * UNIT


def groups():
    """(off, on, word) to the number of codes, in the main setting."""
    lines = (ROOT / "results/differences.tsv").read_text().splitlines()
    head = lines[0].split("\t")
    rows = (dict(zip(head, line.split("\t"))) for line in lines[1:])
    return Counter((int(r["off"]), int(r["on"]), r["word"]) for r in rows
                   if r["target"] == TARGET and r["wait"] == "0" and r["start"] == "0")


def slots(found, side):
    """Where each bundle begins at one side: bundles with the same value stand next to each other, in
    the order of their value at the other side, so that they do not cross."""
    out = {}
    for value in {key[side] for key in found}:
        members = sorted((k for k in found if k[side] == value), key=lambda k: -k[1 - side])
        at = height_of(value) - sum(found[k] for k in members) * STEP / 2
        for key in members:
            out[key] = at
            at += found[key] * STEP
    return out


def text(x, y, words, size, colour, anchor="start", weight="400"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{colour}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{words}</text>')


def signed(cycles):
    return "0" if cycles == 0 else f"{cycles:+d}".replace("-", "\N{MINUS SIGN}")


def codes(count):
    return "1 code" if count == 1 else f"{count} codes"


def draw(theme):
    c, found = COLOURS[theme], groups()
    total = {word: sum(n for key, n in found.items() if key[2] == word) for word in ("exposed", "hidden")}
    everything = sum(found.values())
    starts, ends = slots(found, 0), slots(found, 1)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" '
        'font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" role="img">',
        f"<title>With the mode on, {total['exposed']} of {everything} machine codes get a difference that was not "
        f"there, and {total['hidden']} lose theirs</title>",
        text(16, 30, "How many cycles depend on the secret", 19, c["ink"], weight="600"),
        text(16, 54, f"{everything} machine codes on Ibex, configuration opentitan", 15, c["quiet"]),
        text(LEFT, 90, "mode off", 16, c["ink"], "middle", "600"),
        text(RIGHT, 90, "mode on", 16, c["ink"], "middle", "600"),
    ]
    for cycles in (12, 8, 4, -4):
        y = height_of(cycles)
        parts.append(f'<line x1="{LEFT}" x2="{RIGHT}" y1="{y}" y2="{y}" stroke="{c["grid"]}" stroke-width="1"/>')
        parts.append(text(LEFT - 14, y + 5, signed(cycles), 14, c["quiet"], "end"))
    y = height_of(0)
    parts.append(f'<line x1="{LEFT - 6}" x2="{RIGHT + 6}" y1="{y}" y2="{y}" stroke="{c["zero"]}" stroke-width="1"/>')
    parts.append(text(LEFT - 14, y - 2, "same", 14, c["ink"], "end", "600"))
    parts.append(text(LEFT - 14, y + 15, "time", 14, c["ink"], "end", "600"))
    # The two groups of the story lie on top.
    for key in sorted(found, key=lambda k: ("exposed", "hidden").index(k[2]) + 1 if k[2] in total else 0):
        colour = c.get(key[2], c["rest"])
        for n in range(found[key]):
            y1, y2 = (at[key] + (n + 0.5) * STEP for at in (starts, ends))
            parts.append(f'<line x1="{LEFT}" y1="{y1:.2f}" x2="{RIGHT}" y2="{y2:.2f}" stroke="{colour}" '
                         f'stroke-width="{LINE}"/>')
    for value in sorted({key[1] for key in found}, reverse=True):
        count = sum(n for key, n in found.items() if key[1] == value)
        parts.append(text(RIGHT + 14, height_of(value) + 5, f"{signed(value)}: {codes(count)}", 14, c["quiet"]))
    foot = height_of(-4) + 34
    for n, (word, sentence) in enumerate((("exposed", "no difference until the mode is on"),
                                          ("hidden", "the mode removes the difference"),
                                          (None, "a difference in both states, or in none"))):
        colour, y = c.get(word, c["rest"]), foot + 24 * n
        count = total[word] if word else everything - sum(total.values())
        parts.append(f'<line x1="16" x2="40" y1="{y - 5}" y2="{y - 5}" stroke="{colour}" stroke-width="5"/>')
        parts.append(text(50, y, f"{count} codes: {sentence}", 15, c["ink"], weight="600" if word == "exposed" else "400"))
    return "\n".join(parts) + "\n</svg>\n"


def main():
    status = 0
    for theme in COLOURS:
        path, drawn = ROOT / f"docs/figure-{theme}.svg", draw(theme)
        if "--check" in sys.argv:
            same = path.read_text() == drawn
            status |= not same
            print(f"{path.name}: {'identical' if same else 'DIFFERENT'}")
        else:
            path.parent.mkdir(exist_ok=True)
            path.write_text(drawn)
            print(f"{path.name}: written")
    return status


if __name__ == "__main__":
    sys.exit(main())
