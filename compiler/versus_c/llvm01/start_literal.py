"""Second, separate trial after syntax01 was found to import JSON eagerly."""

import argparse
from pathlib import Path
from statistics import median
import tempfile

import start_defer as prior
from start_defer import s, BASE, MAIN, ROUNDS

SEEDS = (2015323, 2015324)
PAIRS = (("base", "base"), ("base", "literal"), ("both", "literal"))


def literal(base):
    tree = prior.variant(base, True)
    source = tree["syntax01.py"]
    stmt = "            try:\n                raw = json.loads(t)"
    assert source.count(stmt) == source.count("import json\n") == 1
    tree["syntax01.py"] = source.replace("import json\n", "").replace(
        stmt, "            import json\n" + stmt
    )
    return tree


def cases():
    cases = prior.cases()
    cases["strings"] = ((s.EX / "strings.nova").read_bytes(), ["--check"], 0)
    cases["escaped"] = (
        rb'fn main() -> i32 { let x = "a\n\u0041"' + b"\nreturn 0 }",
        ["--emit-c"],
        0,
    )
    cases["surrogate"] = (
        rb'fn main() -> i32 { let x = "\ud800"' + b"\nreturn 0 }",
        ["--check", "--diagnostics=json"],
        1,
    )
    return cases


def schedule(seed):
    tasks = (*MAIN, "strings", "llvm", "object")
    yield from s.lay.schedule(tasks, PAIRS, ["warm"], ROUNDS, seed)
    yield from s.lay.schedule(
        ["llvm"], PAIRS, ["disabled", "fresh"], ROUNDS, seed + 100
    )


def report(folder, seed):
    data = s.replay(folder, cases(), schedule(seed), base=BASE)
    s.report(data)
    for a, b in PAIRS:
        groups = []
        for task in MAIN:
            g = data["warm", a, b, task]
            groups.append([median(y / x for x, y, _ in part) for part in s.sc.parts(g)])
        splits = list(map(median, zip(*groups)))
        worst = max(g[0] for g in groups)
        ok = (
            (splits[0] <= 0.95 and max(splits[1:]) < 1 and worst <= 1.03)
            if a == "base"
            else splits[0] <= 1.03
        )
        print(
            "gate",
            a,
            b,
            ok,
            [round(100 * (v - 1), 2) for v in splits],
            "worst",
            round(100 * (worst - 1), 2),
        )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--folder", type=Path)
    p.add_argument("--repeat", action="store_true")
    p.add_argument("--version", type=int, choices=(17, 19), default=19)
    opts = p.add_mutually_exclusive_group()
    opts.add_argument("--new", type=Path)
    opts.add_argument("--match", action="store_true")
    opts.add_argument("--check", action="store_true")
    args = p.parse_args()
    if args.version != 19 and not args.check:
        p.error("use --check with LLVM 17")
    suffix = "_repeat" if args.repeat else ""
    folder = args.new or args.folder or s.sc.HERE / ("literal19" + suffix)
    seed = SEEDS[args.repeat]
    if args.new or args.check or args.match:
        base = s.files(BASE)
        variants = dict(
            base=base, both=prior.variant(base, True), literal=literal(base)
        )
        lib = s.sc.select(args.version, None)
        versions = dict(
            base=BASE,
            version=args.version,
            llvm=s.sc.digest(lib.read_bytes()),
            seed=seed,
            rounds=ROUNDS,
        )
        with tempfile.TemporaryDirectory() as work:
            s.generate(
                Path(work),
                folder,
                versions,
                variants,
                cases(),
                schedule(seed),
                args.check,
                args.match,
            )
    if not args.check:
        report(folder, seed)


if __name__ == "__main__":
    main()
