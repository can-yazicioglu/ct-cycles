#!/usr/bin/env python3
"""Draw the main figure from results/differences.tsv, once for light and once for dark pages.

Every machine code that branches on a secret is one line, from its difference with the mode off to
its difference with the mode on. Codes with the same two differences lie side by side around these
two values, so a bundle is as thick as it has members.

Usage: python3 tools/make_figure.py [--check]
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = "ibex-opentitan"

# The figure is narrow on purpose, so that its text stays readable on a phone.
WIDTH, HEIGHT = 396, 684
MARGIN = 2
LEFT, RIGHT = 106, 268            # where the lines begin and end
TOP, UNIT = 154, 27               # the height of +12, and of one cycle
LINE, STEP = 1.25, 2.5            # thickness of one line, and distance to the next one
HIGHEST = 12

COLOURS = {
    "light": {"page": "#ffffff", "ink": "#191919", "quiet": "#5f5f5f", "rest": "#949494", "exposed": "#e25a12",
              "hidden": "#257de0"},
    "dark": {"page": "#0d1117", "ink": "#efefef", "quiet": "#a3a3a3", "rest": "#7c7c7c", "exposed": "#e76624",
             "hidden": "#338ced"},
}


STORY = ("exposed", "hidden")  # the words that get a colour


def height_of(cycles):
    return TOP + (HIGHEST - cycles) * UNIT


def groups():
    """(off, on, word) to the number of codes, in the main setting."""
    lines = (ROOT / "results/differences.tsv").read_text().splitlines()
    head = lines[0].split("\t")
    rows = (dict(zip(head, line.split("\t"))) for line in lines[1:])
    return Counter((int(r["off"]), int(r["on"]), r["word"]) for r in rows
                   if r["target"] == TARGET and r["wait"] == "0" and r["start"] == "0")


def text(x, y, words, size, colour, anchor="start", weight="400"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{colour}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{words}</text>')


def signed(cycles):
    return "0" if cycles == 0 else f"{cycles:+d}".replace("-", "\N{MINUS SIGN}")


def codes(found, side, value):
    """How many codes begin or end at this height."""
    count = sum(n for key, n in found.items() if key[side] == value)
    return f"{count} code" + "s" * (count != 1)


def labels(found, side, x, anchor, c):
    parts = []
    for value in sorted({key[side] for key in found}, reverse=True):
        count, y = codes(found, side, value), height_of(value)
        if value:
            parts.append(text(x, y + 5, f"{signed(value)}: {count}", 14, c["quiet"], anchor))
        else:
            parts += [text(x, y - 2, "same time", 14, c["ink"], anchor, "600"),
                      text(x, y + 15, count, 14, c["ink"], anchor)]
    return parts


def draw(theme):
    c, found = COLOURS[theme], groups()
    total = {word: sum(n for key, n in found.items() if key[2] == word) for word in STORY}
    everything = sum(found.values())
    flat = sum(n for key, n in found.items() if key[:2] == (0, 0))
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" '
        'font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" role="img">',
        f"<title>With the mode on, {total['exposed']} of {everything} machine codes get a difference that was not "
        f"there, and {total['hidden']} lose theirs</title>",
        # The colour of the page behind it, for a reader who opens the picture on its own.
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{c["page"]}"/>',
        text(MARGIN, 20, "Cycles by which the two paths differ", 17, c["ink"], weight="600"),
        text(MARGIN, 44, f"{everything} machine codes that branch on a secret.", 15, c["quiet"]),
        text(MARGIN, 64, "Ibex, simulated, configuration opentitan, cache off,", 15, c["quiet"]),
        text(MARGIN, 84, "fast memory, code on a word boundary", 15, c["quiet"]),
        text(LEFT, 128, "mode off", 16, c["ink"], "middle", "600"),
        text(RIGHT, 128, "mode on", 16, c["ink"], "middle", "600"),
    ]
    # Zero is marked outside only, because the codes that never differ are flat lines at this height.
    parts += [f'<line x1="{x}" x2="{x + 6}" y1="{height_of(0)}" y2="{height_of(0)}" stroke="{c["ink"]}" stroke-width="1"/>'
              for x in (LEFT - 8, RIGHT + 2)]
    # The two groups of the story lie on top.
    for key in sorted(found, key=lambda k: STORY.index(k[2]) + 1 if k[2] in STORY else 0):
        colour = c.get(key[2], c["rest"])
        for n in range(found[key]):
            y1, y2 = (height_of(value) + (n - (found[key] - 1) / 2) * STEP for value in key[:2])
            parts.append(f'<line x1="{LEFT}" y1="{y1:.2f}" x2="{RIGHT}" y2="{y2:.2f}" stroke="{colour}" '
                         f'stroke-width="{LINE}"/>')
    parts += labels(found, 0, LEFT - 12, "end", c) + labels(found, 1, RIGHT + 12, "start", c)
    foot = height_of(min(value for key in found for value in key[:2])) + 40
    for n, (count, colour, sentence) in enumerate((
            (total["exposed"], "exposed", "no difference until the mode is on"),
            (total["hidden"], "hidden", "the mode removes the difference"),
            (everything - sum(total.values()) - flat, "rest", "a difference in both states"),
            (flat, "rest", "no difference in either (flat lines)"))):
        y = foot + 24 * n
        parts.append(f'<line x1="{MARGIN}" x2="{MARGIN + 24}" y1="{y - 5}" y2="{y - 5}" stroke="{c[colour]}" '
                     'stroke-width="5"/>')
        parts.append(text(MARGIN + 34, y, f"{count} codes: {sentence}", 14, c["ink"],
                          weight="600" if colour == "exposed" else "400"))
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
