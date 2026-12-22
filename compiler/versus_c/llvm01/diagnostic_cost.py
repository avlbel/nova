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
REACH_NEW = "da9653bb882fead9dcab208b51ade9d71402861a"
SCOPE_BASE = "23a7e34a9afd84f5630415dc31c01126bd5bee93"
SCOPE_NEW = "188262ee6aa2f77d8c0489204bdfdf98d2e0a3ac"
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


def scopes():
    prefix = b"""struct Row { id: i32 }
fn many(flag: bool) -> i32 {
    var a = Array<Row>()
    a.push(Row { id: 1 })
    var result = 0
"""
    block = b"if flag { let r = &a[0]\nresult = result + r.id }\n"
    return prefix + 96 * block + b"return result\n}\n"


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


def study_flags(parser):
    select = parser.add_mutually_exclusive_group()
    select.add_argument("--moves", action="store_true")
    select.add_argument("--reach", action="store_true")
    select.add_argument("--scope", action="store_true")


def study(args):
    if args.scope:
        return SCOPE_BASE, SCOPE_NEW, 201455, "scope_cost"
    if args.reach:
        return MOVE_NEW, REACH_NEW, 201448, "reach_cost"
    if args.moves:
        return MOVE_BASE, MOVE_NEW, 201446, "move_cost"
    return BASE, NEW, 201438, "diagnostic_cost"


def schedule(inputs, repeat, seed):
    if repeat:
        name, cache = repeat
        return lay.schedule([name], PAIRS, [cache], 96, seed + 1)
    return lay.schedule(inputs, PAIRS, lay.CACHES, 48, seed)


def report(root, inputs, repeat, base, new, seed):
    env = json.loads((root / "env.json").read_text())
    assert env["new"] == new and set(env["trees"]) == {"base", "related"}
    data = s.replay(root, inputs, schedule(inputs, repeat, seed), base=base)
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
    study_flags(parser)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--repeat", nargs=2, metavar=("CASE", "CACHE"))
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--new", type=Path)
    choice.add_argument("--match", action="store_true")
    args = parser.parse_args()
    inputs = cases(args.moves or args.reach or args.scope)
    if args.scope:
        inputs["scopes"] = scopes(), ["--check", "--library"], 0
    base, new, seed, prefix = study(args)
    if not __debug__ or (args.new and (args.data or args.new.exists())):
        parser.error("keep assertions, use a fresh directory")
    if args.repeat and (
        args.repeat[0] not in inputs or args.repeat[1] not in lay.CACHES
    ):
        parser.error("unknown case or cache")
    suffix = "_" + "_".join(args.repeat) if args.repeat else ""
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
                schedule(inputs, args.repeat, seed),
                False,
                args.match,
            )
    report(root, inputs, args.repeat, base, new, seed)


if __name__ == "__main__":
    main()
