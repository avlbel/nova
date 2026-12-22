"""Isolate optional process and JSON imports in the stock C11 CLI."""

import argparse
from pathlib import Path
from statistics import median
import tempfile

import startup as s
from startup_accept import cases as original

BASE = "3470f0eee12201419dababc6e491856c2d0cdc37"
MAIN = ("check", "inspect", "c", "ir", "digits", "json")
TASKS = (*MAIN, "llvm", "object")
PAIRS = (("base", "base"), ("base", "process"), ("process", "both"), ("base", "both"))
SEEDS = (2015321, 2015322)
ROUNDS = 32


def variant(tree, both):
    old = tree["nova01.py"]

    def replace(src, pattern, new):
        assert src.count(pattern) == 1, pattern
        return src.replace(pattern, new)

    text = replace(old, "import subprocess\n", "")
    text = replace(
        text,
        "    try:\n        source =",
        """    failures = (OSError, UnicodeError, RecursionError)
    if native or args.store_layout or not (args.check or args.emit_c or args.inspect):
        import subprocess
        failures += (subprocess.CalledProcessError,)
    try:
        source =""",
    )
    text = replace(
        text,
        """    except (
        subprocess.CalledProcessError,
        OSError,
        UnicodeError,
        RecursionError,
    ) as e:""",
        """    except failures as e:""",
    )
    if both:
        text = replace(text, "import json\n", "")
        text = replace(
            text,
            """                text = json.dumps(comp.info, indent=2) + "\\n" if args.inspect else code""",
            '''                text = code
                if args.inspect:
                    import json
                    text = json.dumps(comp.info, indent=2) + "\\n"''',
        )
        text = replace(
            text,
            "            diagnostic = dict(source=",
            "            import json\n            diagnostic = dict(source=",
        )
    return {**tree, "nova01.py": text}


def cases():
    cases = original()
    cases["digits"] = (
        (s.sc.HERE / "direct.nova").read_bytes(),
        ["--opt-ir", "--ir-digits", "--library", "--emit-c"],
        0,
    )
    cases["json"] = (s.BAD, ["--check", "--diagnostics=json"], 1)
    cases["layout"] = (
        (s.ROOT / "queue/entity/access/bind1.nova").read_bytes(),
        ["--inspect", "--library", "--store-layout"],
        0,
    )
    return cases


def schedule(seed):
    return s.lay.schedule(TASKS, PAIRS, s.CACHES, ROUNDS, seed)


def report(folder, seed):
    data = s.replay(folder, cases(), schedule(seed), base=BASE)
    s.report(data)
    for a, b in PAIRS:
        groups = []
        for task in MAIN:
            g = data["warm", a, b, task]
            assert len(g) == ROUNDS and sum(x[2] for x in g) == ROUNDS // 2
            groups.append([median(y / x for x, y, _ in part) for part in s.sc.parts(g)])
        splits = list(map(median, zip(*groups)))
        worst = max(g[0] for g in groups)
        ok = splits[0] <= 0.95 and max(splits[1:]) < 1 and worst <= 1.03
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
    p.add_argument(
        "--accept", help="verify the compiler tree against the measured variant"
    )
    g = p.add_mutually_exclusive_group()
    g.add_argument("--new", type=Path)
    g.add_argument("--match", action="store_true")
    g.add_argument("--check", action="store_true")
    args = p.parse_args()
    if args.version != 19 and not args.check:
        p.error("use --check with LLVM 17")
    if args.new and (args.new.exists() or args.folder):
        p.error("choose a new path")
    suffix = "_repeat" if args.repeat else ""
    folder = args.new or args.folder or s.sc.HERE / ("defer19" + suffix)
    seed = SEEDS[args.repeat]
    if args.new or args.check or args.match or args.accept:
        base = s.files(BASE)
        variants = dict(
            base=base, process=variant(base, False), both=variant(base, True)
        )
        if args.accept:
            assert variants["both"] == s.files(args.accept)
            print("accepted compiler tree", args.accept)
        if args.new or args.check or args.match:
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
