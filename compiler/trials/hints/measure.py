"""Two distinct paired runs, for preflight and the exact successful final programs."""

import argparse
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from random import Random
from statistics import median
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from impact.why.measure import LOOP, reference
from trials.fields.measure import ORDERS, qualifies
from trials.hints.case import HERE, DATA, SEATS, module
from trials.pick import programs
from trials.repair.native import invoke
from versus_c.residue.kernels import TOOLCHAINS
from versus_c.residue.series import Case, Study


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str

    def generate(self):
        if self.mode.startswith("nova_"):
            return Compiler(self.text).build(True) + programs.BRIDGE
        return self.text


def inputs(seed):
    # One value in every bin of four including both sides of the hot-client cutoff.
    rng = Random(seed)
    xs = [4 * i + rng.randrange(4) for i in range(4096)]
    for x in (0, 15, 16, 63, 64, 4095, 4096, 8191, 8192, 16383):
        xs[x // 4] = x
    parts = [rng.sample(xs, len(xs)) for _ in range(8)]
    all_values = sum(parts, [])
    return dict(zip(ORDERS, (parts[0] * 8, all_values, sorted(all_values)), strict=True))


def verify(tests, exe, kernel):
    for xs, ys in tests:
        assert invoke(exe, xs)[0] == ys


def build_suite(oracle, *, admit=False):
    if not admit:
        from trials.hints.score import tables

        _, grades = tables()
    seed = 191266 if admit else 191267
    vectors = inputs(seed)
    cases = {}
    owners = {}
    for m in DATA:
        names = {}
        if admit:
            entries = {"nova_fixed": oracle.FIXED[m], "nova_wide": oracle.WIDE[m]}
        else:
            for s in SEATS:
                code, ok = grades[s, m, "final"]
                if ok:
                    owners[s, m] = names.setdefault(code, "nova_" + s)
            entries = {v: k for k, v in names.items()}
        kernels = {
            k: Kernel(reference(m, k, oracle.FORMULA[m]), k)
            for k in (("c",) if admit else programs.REFS)
        }
        for key, code in entries.items():
            kernels[key] = Kernel(module(m, code) + LOOP, key)
        pairs = tuple(("c", k) for k in kernels)
        samples = {o: (xs, [oracle.level(m, x) for x in xs], 8192) for o, xs in vectors.items()}
        tests = [
            (xs, [oracle.level(m, x) for x in xs])
            for xs in (
                [],
                [0],
                [1],
                [16383],
                [15, 16, 63, 64, 4095, 4096, 8191, 8192] * 3,
                list(range(16384)),
            )
        ]
        cases[m] = Case(kernels, samples, pairs, partial(verify, tests))
    return Study(cases, seed, 30), owners


def metrics(study, root, verbose=True):
    groups = study.replay(root)
    stats = {}
    for (m, tool, order, base, key), rows in groups.items():
        assert base == "c"
        ratio = median(y / x for x, y, *_ in rows)
        peak = max(r[-1] for r in rows)
        stats.setdefault((m, tool, key), {})[order] = (ratio, peak)
    if verbose:
        print("task tool kernel paired % repeat distinct grouped peak KiB pass")
        for (m, tool, key), obs in sorted(stats.items()):
            print(
                m,
                tool,
                key,
                *[round((obs[o][0] - 1) * 100, 2) for o in ORDERS],
                max(v[1] for v in obs.values()),
                qualifies(obs, 1.10),
            )
    return stats


def admission(study, root, verbose=True):
    stats = metrics(study, root, verbose)
    return all(qualifies(stats[m, "gcc", "nova_fixed"], 1.10) for m in DATA)


def accepted(owners, stats, tool, limit=1.10):
    return {(s, m) for (s, m), k in owners.items() if qualifies(stats[m, tool, k], limit)}


def results(study, owners, root):
    from trials.hints.score import outcomes

    stats = metrics(study, root)
    for tool in TOOLCHAINS:
        for limit in (1.05, 1.10, 1.20):
            ok = accepted(owners, stats, tool, limit)
            print(tool, limit, [(r["arm"], r["passed"], r["cost"]) for r in outcomes(ok)])
    ok = accepted(owners, stats, "gcc")
    for block in range(8):
        print(
            "omit", block, [(r["arm"], r["passed"], r["cost"]) for r in outcomes(ok, exclude=block)]
        )
    for order in ("AB", "BA"):
        print(order, [(r["arm"], r["passed"], r["cost"]) for r in outcomes(ok, order=order)])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--admission", action="store_true")
    p.add_argument("--oracle", type=Path)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--new", type=Path)
    g.add_argument("--check", action="store_true")
    g.add_argument("--sanitize", action="store_true")
    g.add_argument("--detail", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.oracle:
        if not args.admission:
            p.error("external frozen oracle only before enrollment")
        sys.path.insert(0, str(args.oracle))
        import oracle
    else:
        from trials.hints import oracle
    study, owners = build_suite(oracle, admit=args.admission)
    folder = args.new or HERE / ("admission" if args.admission else "native")
    if args.new or args.sanitize or args.check:
        if args.new and folder.exists():
            p.error("use an unused directory")
        with tempfile.TemporaryDirectory() as d:
            paths, builds = study.prepare(Path(d), args.sanitize)
            if args.new:
                study.run(folder, paths, builds)
    if args.detail:
        study.report(folder)
    elif not (args.sanitize or args.check):
        if args.admission:
            if not admission(study, folder):
                raise SystemExit("not eligible")
        else:
            results(study, owners, folder)
