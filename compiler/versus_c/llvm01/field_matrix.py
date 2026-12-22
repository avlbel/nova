"""Audit the remaining field choices at the default candidate location."""

from array import array
import os
from random import Random
from statistics import median, quantiles
from struct import pack, unpack

from fields_guard import OPS, FIELDS
from fields_time import Study, Solo, ct, levels, lt, runtime, wc, app
from wide_time import pct

KINDS = ("00ne", "00lt", "01ne", "01lt", "01gt", "10ne", "10lt", "11gt")
CONTROLS = ("c", "cpp", "rust", "goose", "gcc", "clang", "llvm")
PAIRS = tuple((f"c{gap}", "solo0") for gap in wc.GAPS) + tuple(
    (m + "0", "solo0") for m in (*CONTROLS[1:], "solo")
)


def decode(kind):
    return int(kind[0]), int(kind[1]), {"gt": ">", "ne": "!=", "lt": "<"}[kind[2:]]


def model(kind, rows):
    a, b, op = decode(kind)
    values = [unpack("ii", pack("Q", v)) for v in rows]
    kept = [v for v, x, y in zip(rows, values, values[1:]) if OPS[op](x[a], y[b])]
    return array("Q", [len(kept), *kept, *rows[len(kept) :]])


def inputs(kind, n, density):
    a, b, op = decode(kind)
    rng = Random(n * 8 + density + 201483)
    regular = [(i + 1) * density // 8 != i * density // 8 for i in range(n - 1)]
    random = regular.copy()
    rng.shuffle(random)
    for order, mask in (
        ("regular", regular),
        ("random", random),
        ("prefix", sorted(regular, reverse=True)),
    ):
        x = [0, -1]
        rows = array("Q", [app.record(*x)])
        for i, yes in enumerate(mask):
            if op == "!=":
                delta = rng.choice((-1, 1)) if yes else 0
            else:
                delta = (1 if op == "<" else -1) * (1 if yes else -rng.randrange(2))
            y = [0, 0]
            y[b] = x[a] + delta
            y[1 - b] = i + 1 - n // 2
            rows.append(app.record(*y))
            x = y
        out = model(kind, rows)
        assert out[0] == (n - 1) * density // 8
        assert list(out[1 : 1 + out[0]]) == [v for v, yes in zip(rows, mask) if yes]
        yield order, rows, out


class Matrix(Study):
    kinds = KINDS
    model = staticmethod(model)

    def programs(self):
        for name, case in self.cases.items():
            for tool in runtime.TOOLCHAINS:
                for base, kernel in case.kernels.items():
                    for gap in wc.GAPS if base == "c" else (0,):
                        yield (name, tool, f"{base}{gap}"), kernel


def make(p, kind):
    factory = lt.program(p)
    a, b, op = decode(kind)
    kernels = {
        m: factory(app.comparison(m, FIELDS[a], op, FIELDS[b]), m)
        for m in (*CONTROLS, "solo")
    }
    macros = ("FIRST", "STOCK")
    driver = app.checker(macros[a], op, macros[b])
    cases = {}
    for name, density in ct.TASKS.items():
        samples = {}
        for n, reps in zip(ct.rk.SIZES, (65536, 512, 16), strict=True):
            for order, rows, out in inputs(kind, n, density):
                samples[f"{n}-{order}"] = rows, out, reps
        cases[name] = ct.rk.Case(kernels, samples, PAIRS, None)
    study = Matrix(cases, 201483 + KINDS.index(kind), 24, driver)
    study.kind, study.version = kind, 19
    return study


def report(groups):
    peak = max(v[4] for rows in groups.values() for v in rows)
    ratios = {k: runtime.ratios(rows) for k, rows in groups.items()}
    worst = {}
    for mode in CONTROLS:
        cells = {k: r for k, r in ratios.items() if k[3].rstrip("0123456789") == mode}
        scores = {}
        for key, r in cells.items():
            scores[key[:3]] = max(scores.get(key[:3], 0), r[0])
        assert len(scores) == 54
        worst[mode] = scores
        k = max(cells, key=lambda key: cells[key][0])
        qs = quantiles([y / x for x, y, *_ in groups[k]], method="inclusive")
        print(
            mode,
            pct(median(v[0] for v in cells.values())),
            pct(cells[k][0]),
            *k[:4],
            list(map(pct, qs)),
            list(map(pct, cells[k][1:])),
        )
    totals = {}
    for mode in ("c", "gcc", "clang"):
        for (case, tool, order), x in worst[mode].items():
            key = (case, tool, order.split("-")[0])
            totals[key] = max(totals.get(key, 0), x)
    assert len(totals) == 18
    passed = sum(x <= 1.10 for x in totals.values())
    fast = sum(x <= 0.90 for x in worst["llvm"].values())
    for key, r in ratios.items():
        if key[3] == key[4] and not 0.95 <= r[0] <= 1.05:
            print("noise", *key[:3], list(map(pct, r)))
    ok = (
        passed >= 15
        and fast >= 45
        and peak <= 32768
        and max(worst["c"].values()) <= 1.25
        and max(worst["llvm"].values()) <= 1.05
    )
    print("gate", kind, passed, fast, peak, sum(map(len, groups.values())), ok)


if __name__ == "__main__":
    kind = os.environ["FIELDS"]
    with levels.profiles(Solo) as p:
        runtime.cli(make(p, kind), runtime.HERE / f"matrix_{kind}19", report)
