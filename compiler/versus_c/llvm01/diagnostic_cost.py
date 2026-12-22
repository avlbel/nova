"""CLI compatibility and process latency before and after borrow or move diagnostics."""

import argparse
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import startup as s
from startup import lay, sc

BASE = "f5d751b5a78d334566afaecf7820db9fdc486bdb"
NEW = "b0ae0231a610e9075e4f988f629129157c98b580"
MOVE_BASE = "e1edccc5d0789d844fee031be822538834f93aa1"
MOVE_NEW = "76bbccc9582470be291ab4f0190998b46d415249"
MOVED = b"""fn split(a: Array<i32>, left: bool) -> usize {
    if left {
        let b = a
    } else {
        let c = a
    }
    return a.len
}
"""
PAIRS = (("base", "base"), ("base", "related"))
BAD = b"""struct Row { id: i32 }
fn shift(a: &mut Array<Row>) -> i32 {
    let r = &a[0]
    a.remove(0)
    return r.id
}
"""


def branches():
    # Keep one more name in the moved state after each join.
    rows = ["fn many(left: bool) -> usize {"]
    for i in range(96):
        rows += [
            f"let a{i} = Array<i32>()",
            f"if left {{ let b = a{i} }} else {{ let c = a{i} }}",
        ]
    return ("\n".join(rows) + "\nreturn 0\n}\n").encode()


def cases(moves=False):
    common = s.programs()
    inputs = {k: common[k] for k in ("check", "inspect", "llvm")}
    flags = ["--check", "--library"]
    inputs["borrow"] = BAD, flags, 1
    if moves:
        inputs["transfer"] = MOVED, flags, 1
        inputs["branches"] = branches(), flags, 0
    inputs["native"] = MOVED if moves else BAD, [*flags, "--backend", "llvm"], 1
    return inputs


def schedule(inputs, repeat, moves=False):
    seed = 201446 if moves else 201438
    if repeat:
        name, cache = repeat
        return lay.schedule([name], PAIRS, [cache], 96, seed + 1)
    return lay.schedule(inputs, PAIRS, lay.CACHES, 48, seed)


def report(root, inputs, repeat, moves=False):
    base, new = (MOVE_BASE, MOVE_NEW) if moves else (BASE, NEW)
    env = json.loads((root / "env.json").read_text())
    assert env["new"] == new and set(env["trees"]) == {"base", "related"}
    data = s.replay(root, inputs, schedule(inputs, repeat, moves), base=base)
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
    parser.add_argument("--moves", action="store_true")
    parser.add_argument("--data", type=Path)
    parser.add_argument("--repeat", nargs=2, metavar=("CASE", "CACHE"))
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--new", type=Path)
    choice.add_argument("--match", action="store_true")
    args = parser.parse_args()
    inputs = cases(args.moves)
    base, new = (MOVE_BASE, MOVE_NEW) if args.moves else (BASE, NEW)
    if not __debug__ or (args.new and (args.data or args.new.exists())):
        parser.error("keep assertions, use a fresh directory")
    if args.repeat and (
        args.repeat[0] not in inputs or args.repeat[1] not in lay.CACHES
    ):
        parser.error("unknown case or cache")
    suffix = "_" + "_".join(args.repeat) if args.repeat else ""
    prefix = "move_cost" if args.moves else "diagnostic_cost"
    root = args.new or args.data or sc.HERE / (prefix + suffix)
    if args.new or args.match:
        variants = dict(base=s.files(base), related=s.files(new))
        with TemporaryDirectory() as work:
            s.generate(
                Path(work),
                root,
                dict(base=base, new=new),
                variants,
                inputs,
                schedule(inputs, args.repeat, args.moves),
                False,
                args.match,
            )
    report(root, inputs, args.repeat, args.moves)


if __name__ == "__main__":
    main()
