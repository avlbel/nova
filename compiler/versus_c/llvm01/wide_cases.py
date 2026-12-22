"""Prespecified placements and the D104 gate with an extra quad control."""

from statistics import median

from versus_c.llvm01.placement import GAPS
from versus_c.llvm01.unroll_matrix import gate as previous_gate

CONTROLS = (
    "c",
    "skip",
    "cpp",
    "rust",
    "goose",
    "gcc",
    "clang",
    "llvm",
    "route",
    "joint",
    "current",
    "quad",
)
MODULES = ("solo", "one", "two")


def positions(neighbors):
    """Candidate name, its own padding and the reference padding."""
    if neighbors:
        return (("one", 0, 0), ("two", 0, 0))
    return tuple(("solo", 4 * g, g) for g in GAPS)


def variants(mode, neighbors):
    if mode == "solo":
        return (0,) if neighbors else tuple(4 * g for g in GAPS)
    if mode in MODULES:
        return (0,)
    return GAPS if mode == "c" or not neighbors else (0,)


def pairs(neighbors):
    for base, gap, peer in positions(neighbors):
        target = f"{base}{gap}"
        for g in GAPS:
            yield f"c{g}", target
        for mode in CONTROLS[1:]:
            yield f"{mode}{peer}", target
        yield "solo0", target
        if neighbors:
            yield target, target


def check_placement(row, ref):
    gap = int(row["gap"])
    assert int(row["actual"]) == gap
    assert int(row["entry"]) == int(ref["entry"]) + gap
    assert int(row["loop"]) == int(row["entry"]) + int(ref["loop_offset"])
    assert int(row["loop"]) % 64 == 0
    assert row["hot"] == ref["hot"]


def gate(data, peak):
    passed, fast, violations = previous_gate(data, peak)
    if median(data["quad"].values()) > 1:
        violations.append("median quad")
    if max(data["quad"].values()) > 1.25:
        violations.append("max quad")
    return passed, fast, violations


def compare(scores):
    """Check all medians, plus repeatability on both labels for the same input."""
    assert len(scores) == 54
    inside = sum(0.90 <= s[0] <= 1.10 for s in scores.values())
    repeat = []
    for case, order in sorted({(k[0], k[2]) for k in scores}):
        rows = [scores[case, tool, order] for tool in ("gcc", "clang")]
        if all(r[0] > 1.10 and min(r) > 1 for r in rows) or all(
            r[0] < 0.90 and max(r) < 1 for r in rows
        ):
            repeat.append((case, order))
    return inside, repeat, inside / len(scores) >= 0.95 and not repeat
