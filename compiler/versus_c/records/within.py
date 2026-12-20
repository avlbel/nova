"""Two warmed configurations on the same buffers, then reversed in another process."""

from array import array
from dataclasses import dataclass
import json
from math import sqrt
import os
from pathlib import Path
from statistics import median
import subprocess as sp
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.records.layout import (
    HERE,
    DRIVER,
    Study,
    Case,
    match,
    band,
    direction,
    suite as previous,
)
from versus_c.records.domain import ORDERS
from versus_c.calls.measure import environment, read, write
from versus_c.residue.kernels import digest

SEED = 201261
MODES = ("c", "shared", "direct")
POINTS = ("0000", "0808", "0008", "0001", "0010", "0888")
TAGS = ("half", "last", "full")
PAIRS = tuple((k + p[:2], k + p[2:]) for p in POINTS for k in MODES)
ROOT = HERE / "within"


@dataclass(frozen=True)
class Block:
    # Times follow physical order. The second launch always reverses the first.
    first: int
    second: int
    third: int
    fourth: int
    flip: int

    def scatter(self):
        a, b, c, d = self.first, self.second, self.third, self.fourth
        inside = (abs(b / a - 1) + abs(d / c - 1)) / 2
        across = (abs(d / a - 1) + abs(b / c - 1)) / 2
        return inside, across

    def changes(self):
        a, b, c, d = self.first, self.second, self.third, self.fourth
        if self.flip:
            return d / c, a / b
        return b / a, c / d


def intervals(path, xs, ys, reps, first, second):
    result = sp.run(
        [path, str(len(xs)), str(reps), first, second],
        input=array("Q", xs).tobytes(),
        capture_output=True,
        check=True,
        timeout=30,
        cwd=path.parent,
        env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
    )
    assert result.stdout == 2 * array("Q", ys).tobytes()
    x, y, peak = map(int, result.stderr.split())
    assert min(x, y, peak) > 0
    return x, y, peak


class Repeat(Study):
    def prepare(self, tmp, sanitize=False, inspect=False):
        paths, builds = super().prepare(tmp, sanitize, inspect)
        original = {
            (r["case"], r["tool"], r["mode"]): r["payload"]
            for r in read(HERE / "layout" / "builds.csv")
        }
        for r in builds:
            assert original[r["case"], r["tool"], r["mode"]] == r["payload"]
        for (case, _, _), path in paths.items():
            for point in POINTS:
                a, b = point[:2], point[2:]
                for left, right in ((a, b), (b, a)):
                    intervals(path, [], [], 2, left, right)
                    for xs, ys, _ in self.cases[case].samples.values():
                        intervals(path, xs, ys, 2, left, right)
        print(
            "checked pairs",
            len(paths) * len(POINTS) * 2 * (1 + len(TAGS) * len(ORDERS)),
            flush=True,
        )
        return paths, builds

    def run(self, root, paths, builds):
        cpu = min(os.sched_getaffinity(0))
        os.sched_setaffinity(0, {cpu})
        env = environment(cpu)
        env.update(seed=self.seed, rounds=self.rounds, driver=digest(self.driver_bytes))
        root.mkdir()
        (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
        write(root / "inputs.csv", list(self.inputs()))
        write(root / "builds.csv", builds)
        rows = []
        for plan in self.schedule():
            if plan["position"] == 0:
                print("round", plan["round"] + 1, flush=True, file=sys.stderr)
            key, tool = plan["case"], plan["tool"]
            xs, ys, reps = self.cases[key].samples[plan["order"]]
            mode = plan["a"][:-2]
            assert mode == plan["b"][:-2]
            path = paths[key, tool, mode]
            a, b = plan["a"][-2:], plan["b"][-2:]
            if plan["flip"]:
                a, b = b, a
            x, y, p = intervals(path, xs, ys, reps, a, b)
            z, w, q = intervals(path, xs, ys, reps, b, a)
            # Store first-launch A and B in Study's normal logical order.
            if plan["flip"]:
                x, y = y, x
                z, w = w, z
            rows.append(
                dict(
                    plan, ns_a=x, ns_b=y, peak_a=p, peak_b=p, ns_b2=z, ns_a2=w, peak2=q
                )
            )
        write(root / "timing.csv", rows)

    def report(self, root):
        groups = self.replay(root)
        blocks = {}
        peak = 0
        for row in read(root / "timing.csv"):
            key = tuple(row[k] for k in ("case", "tool", "order", "a", "b"))
            entries = blocks.setdefault(key, [])
            x, y, flip, p, q = groups[key][len(entries)]
            z, w, r = map(int, (row["ns_b2"], row["ns_a2"], row["peak2"]))
            assert p == q and min(z, w, r) > 0
            peak = max(peak, p, r)
            if flip:
                x, y = y, x
                z, w = w, z
            entries.append(Block(x, y, z, w, flip))
        print("blocks", sum(map(len, blocks.values())), "peak KiB", peak)
        for case in self.cases:
            for tool in ("gcc", "clang"):
                for tag in TAGS:
                    for a, b in PAIRS:
                        key = f"1024-{tag}"
                        data = [blocks[case, tool, key + "-" + o, a, b] for o in ORDERS]
                        if a == b:
                            spreads = [
                                tuple(map(median, zip(*(r.scatter() for r in g))))
                                for g in data
                            ]
                            passed = all(y >= 0.10 and x <= y / 2 for x, y in spreads)
                            print(
                                "self",
                                case,
                                tool,
                                tag,
                                a,
                                passed,
                                *(f"{100 * x:.2f}/{100 * y:.2f}" for x, y in spreads),
                            )
                        else:
                            q, sub = compare(data)
                            print(
                                "pair",
                                case,
                                tool,
                                tag,
                                a,
                                b,
                                band(q),
                                band(sub),
                                direction((q, sub, peak)),
                            )


def compare(data):
    q, sub = [], []
    for rows in data:
        pairs = [r.changes() for r in rows]
        ratios = [sqrt(a * b) for a, b in pairs]
        h = len(rows) // 2
        q.append(median(ratios))
        sub.extend([median(ratios[:h]), median(ratios[h:])])
        for i in (0, 1):
            sub.append(median(x for x, r in zip(ratios, rows) if r.flip == i))
            sub.append(median(pair[i] for pair in pairs))
    return q, sub


def suite():
    cases = {}
    for key, case in previous().cases.items():
        apps = {k: case.kernels[k] for k in MODES}
        samples = {k: v for k, v in case.samples.items() if k.split("-")[1] in TAGS}
        cases[key] = Case(apps, samples, PAIRS, case.verify)
    driver = DRIVER.read_text().replace("int main(", "static int single(")
    assert driver.count("static int single(") == 1
    driver += (HERE / "within_driver.c").read_text()
    return Repeat(cases, SEED, 32, driver.encode())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if "--match" in sys.argv:
        match(suite(), ROOT)
    elif "--verdict" in sys.argv:
        suite().report(ROOT)
    else:
        suite().cli(ROOT)
