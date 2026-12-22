"""CLI compatibility and process latency before and after borrow diagnostics."""

import argparse
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import startup as s
from startup import lay, sc

BASE = "f5d751b5a78d334566afaecf7820db9fdc486bdb"
NEW = "b0ae0231a610e9075e4f988f629129157c98b580"
PAIRS = (("base", "base"), ("base", "related"))
BAD = b"""struct Row { id: i32 }
fn shift(a: &mut Array<Row>) -> i32 {
    let r = &a[0]
    a.remove(0)
    return r.id
}
"""


def cases():
    common = s.programs()
    inputs = {k: common[k] for k in ("check", "inspect", "llvm")}
    flags = ["--check", "--library"]
    inputs["borrow"] = BAD, flags, 1
    inputs["native"] = BAD, [*flags, "--backend", "llvm"], 1
    return inputs


def schedule(inputs, repeat):
    if repeat:
        name, cache = repeat
        return lay.schedule([name], PAIRS, [cache], 96, 201439)
    return lay.schedule(inputs, PAIRS, lay.CACHES, 48, 201438)


def report(root, inputs, repeat):
    env = json.loads((root / "env.json").read_text())
    assert env["new"] == NEW and set(env["trees"]) == {"base", "related"}
    data = s.replay(root, inputs, schedule(inputs, repeat), base=BASE)
    s.report(data)
    scores = []
    warm = []
    flagged = set()
    for (cache, a, b, name), rows in data.items():
        score = median(y / x for x, y, _ in rows)
        if a != b:
            scores.append(score)
            if cache == "warm":
                warm.append(score)
        if score > 1.05 or (a == b and score < 0.95):
            flagged.add((name, cache))
    if not repeat:
        assert len(warm) == len(inputs)
        print("warm median <= 105%", median(warm) <= 1.05)
    print("all <= 110%", max(scores) <= 1.10, "flagged", sorted(flagged))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--repeat", nargs=2, metavar=("CASE", "CACHE"))
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--new", type=Path)
    choice.add_argument("--match", action="store_true")
    args = parser.parse_args()
    inputs = cases()
    if not __debug__ or (args.new and (args.data or args.new.exists())):
        parser.error("keep assertions, use a fresh directory")
    if args.repeat and (
        args.repeat[0] not in inputs or args.repeat[1] not in lay.CACHES
    ):
        parser.error("unknown case or cache")
    suffix = "_" + "_".join(args.repeat) if args.repeat else ""
    root = args.new or args.data or sc.HERE / ("diagnostic_cost" + suffix)
    if args.new or args.match:
        variants = dict(base=s.files(BASE), related=s.files(NEW))
        with TemporaryDirectory() as work:
            s.generate(
                Path(work),
                root,
                dict(base=BASE, new=NEW),
                variants,
                inputs,
                schedule(inputs, args.repeat),
                False,
                args.match,
            )
    report(root, inputs, args.repeat)


if __name__ == "__main__":
    main()
