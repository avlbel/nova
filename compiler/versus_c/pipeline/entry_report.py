"""Prespecified visibility comparisons and direct gates for both C compilers."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.pipeline.entry import suite
from versus_c.pipeline.report import load, band, ratios
from versus_c.pipeline.inputs import HERE, TASKS, ORDERS


def main():
    study = suite()
    groups = load(study, HERE / "entry")
    for task in TASKS:
        for tool in ("gcc", "clang"):
            for a, b in study.cases[task].pairs:
                values = [ratios(groups[task, tool, o, a, b]) for o in ORDERS]
                overall = [v[0] for v in values]
                splits = [r for v in values for r in v[1:]]
                status = "."
                if a == "narrow":
                    passed = (
                        max(overall) <= 1.10
                        if tool == "gcc"
                        else max(overall) <= 0.90 and max(splits) < 1
                    )
                    status = "contrast=" + str(passed)
                if (a, b) == ("c", "force32"):
                    peak = max(row[4] for o in ORDERS for row in groups[task, tool, o, a, b])
                    status = "gate=" + str(max(overall) <= 1.1 and peak <= 32768)
                print(task, tool, a, b, band(overall), band(splits), status)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
