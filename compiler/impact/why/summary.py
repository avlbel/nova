"""Separate pairs with matched guarantees from the common valid-input-only baseline."""

from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.why.measure import HERE, suite
from trials.fields.measure import ORDERS, qualifies
from versus_c.calls.measure import read
from versus_c.residue.kernels import TOOLCHAINS


def summarize(root):
    study = suite()
    groups = study.replay(root)
    builds = read(root / "builds.csv")
    print("relative to the first, paired %", *ORDERS, "AB BA across orders, peak, pass")
    for tool in TOOLCHAINS:
        for name, case in study.cases.items():
            for a, b in case.pairs:
                obs = {}
                split = []
                for order in ORDERS:
                    rows = groups[name, tool, order, a, b]
                    obs[order] = median(y / x for x, y, *_ in rows), max(r[-1] for r in rows)
                for flip in (0, 1):
                    split.append(
                        median(
                            y / x
                            for o in ORDERS
                            for x, y, f, *_ in groups[name, tool, o, a, b]
                            if f == flip
                        )
                    )
                print(
                    tool,
                    name,
                    a,
                    b,
                    *[round((r - 1) * 100, 2) for r in ([obs[o][0] for o in ORDERS] + split)],
                    max(v[1] for v in obs.values()),
                    qualifies(obs, 1.10),
                )
        for mode in study.cases["band"].kernels:
            rows = [r for r in builds if r["mode"] == mode and r["tool"] == tool]
            print(
                tool,
                mode,
                "median bytes, build ms",
                median(int(r["size"]) for r in rows),
                round(median(int(r["ns"]) for r in rows) / 1e6, 2),
            )


if __name__ == "__main__":
    summarize(HERE / "native")
