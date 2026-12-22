"""Inputs beyond those of constant-time-mcu, for branch directions that random values miss."""

HIGH = 1 << 32
TOP = 0xFFFFFFFF_00000000

EXTRA = {
    # clang compares the upper halves of x0 + y0 and y0 first. They are equal when the upper half
    # of x0 plus the carry from the lower half is zero. No random value of the corpus reaches that,
    # only its two inputs of all zeros and all ones.
    "ct_add128": [
        ("equal", {"x": [0, 0], "y": [5, 0]}),
        ("equal", {"x": [7, 1], "y": [9 * HIGH, 3]}),
        ("equal", {"x": [TOP | 0xFFFFFFFF, 1], "y": [1, 1]}),
        ("equal", {"x": [TOP | 1, 1], "y": [HIGH | 0xFFFFFFFF, 1]}),
        ("differ", {"x": [HIGH, 0], "y": [5, 0]}),
        ("differ", {"x": [1 << 40, 1], "y": [9 * HIGH, 3]}),
        ("differ", {"x": [TOP, 1], "y": [HIGH, 1]}),
        ("differ", {"x": [1, 1], "y": [TOP | 0xFFFFFFFF, 1]}),
    ],
}
