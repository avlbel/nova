"""Cross the two placements independently. A is the reference, B the candidate."""

from statistics import median

from versus_c.llvm01.placement import GAPS
from versus_c.llvm01.unroll import CANDIDATES

VARIANTS = ("current", *CANDIDATES)
FOCUS = "4096-regular"


def crossed(mode):
    for i in GAPS:
        for j in GAPS:
            yield f"c{i}", f"{mode}{j}"


def focus():
    for m in VARIANTS:
        yield from crossed(m)
    for m in ("c", *VARIANTS):
        for gap in GAPS:
            yield f"{m}0", f"{m}{gap}"
    for m in CANDIDATES:
        for gap in GAPS:
            yield f"current{gap}", f"{m}{gap}"


def comparisons(mode, controls):
    yield from crossed(mode)
    for j in GAPS:
        for m in controls:
            if m != "c":
                yield f"{m}{j}", f"{mode}{j}"
        yield f"{mode}0", f"{mode}{j}"


def effect(scores):
    low, high = min(scores, key=lambda x: x[0]), max(scores, key=lambda x: x[0])
    return high[0] - low[0], all(a < b for a, b in zip(low, high, strict=True))


def gate(data, peak):
    """One position and version. C values are already worst over C placements."""
    totals = {}
    for mode in ("c", "gcc", "clang"):
        for (task, tool, order), value in data[mode].items():
            key = task, tool, order.split("-")[0]
            totals[key] = max(totals.get(key, 0), value)
    assert len(totals) == 18 and all(len(row) == 54 for row in data.values())
    passed = sum(x <= 1.10 for x in totals.values())
    fast = sum(x <= 0.90 for x in data["llvm"].values())
    violations = []
    if peak > 32768:
        violations.append("memory")
    if passed < 15:
        violations.append("C/C11")
    if fast < 45:
        violations.append("llvm speedup")
    for mode, limit in (
        ("c", 1.25),
        ("llvm", 1.05),
        ("route", 1.25),
        ("joint", 1.25),
        ("current", 1.25),
    ):
        if max(data[mode].values()) > limit:
            violations.append("max " + mode)
    for mode, limit in (("route", 1.05), ("joint", 1.0), ("current", 1.0)):
        if median(data[mode].values()) > limit:
            violations.append("median " + mode)
    return passed, fast, violations
