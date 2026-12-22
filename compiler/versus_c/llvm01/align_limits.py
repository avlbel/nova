"""Apply the held-out screen per aligned placement before rounding ratios."""

from statistics import median


def violations(mode, values):
    failures = []
    limit = {"c": 1.25, "current": 1.25, "llvm": 1.05}.get(mode)
    if limit is not None and max(values) > limit:
        failures.append("maximum")
    if mode == "current" and median(values) > 1:
        failures.append("median")
    return failures
