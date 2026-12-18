"""Replay both witness corpora, check each outcome, and sum short-search misses."""
import argparse
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.audit.verify import evaluate, summarize, inspect, LIMIT
from impact.budget.study import read
from impact.guards.study import DOMAIN
from impact.returns import cases
from impact.returns.effects import MAX, Trap
from impact.returns.native import run, check
from impact.reuse import cases as negative
from impact.staged.study import corpus
from impact.transfer.study import verify_file
from impact.witness.examples import texts
from impact.witness.probe import encoded
from trials.tasks import render

METHODS = ("direct", "packed", "split")


def fixtures():
    for group, name, src, reference in corpus():
        yield group, name, src, reference
    for name in cases.PRIOR + cases.EXTRA:
        yield "chains", name, cases.sources(name), partial(cases.reference, name)


def digest(values):
    return sha256(json.dumps(list(map(encoded, values)), separators=(",", ":")).encode()).hexdigest()


def series():
    folder = HERE.parent/"witness"
    probes = {(r.get("group", "chains"), r["name"], r["method"]): r
              for path in ("matrix.csv", "chains.csv") for r in read(folder/path)}
    for group, name, src, reference in fixtures():
        a, b, entry, target = src
        raw = a.encode(), b.encode()
        left, right = evaluate(raw, entry, target, group == "chains")
        expected = [[reference(x, rev)[1] for x in DOMAIN] for rev in (0, 1)]
        assert (left, right) == ((expected[0], 1), (expected[1], 1)), (group, name)
        changed = {x for x in DOMAIN if expected[0][x] != expected[1][x]}
        code, result = summarize(left, right)
        assert code == int(not changed) and result["changed"] == len(changed)
        assert result.get("x") == min(changed, default=None)
        found = {}
        for m in METHODS:
            row = probes.pop((group, name, m))
            assert int(row["observed"]) == len(changed)
            hit = next((x for x in map(int, row["probes"].split()) if x in changed), None)
            assert row["x"] == (str(hit) if hit is not None else "")
            found[m] = int(hit is not None)
        yield dict(group=group, name=name, changed=len(changed), x=result.get("x", ""),
                   processes=sum(result["processes"]), **found,
                   before=digest(left[0]), after=digest(right[0]))
    assert not probes


def controls():
    def zero(line):
        return Trap("zero divisor", f"{line}:8")

    def custom(cond, value, body):
        return tuple(render(dict(core=f"if {cond} {{ return {v} }}\nreturn 1", output=body))
                     for v in (value, 1))

    for name in sorted(negative.NEGATIVE):
        raw = [s.encode() for s in negative.sources(name)[:2]]
        assert inspect(*raw, run=True, chains=True)[0] == 2

    final = custom("x == 2047", 0, "return 1 / core(x)")
    overflow = custom("x == 1024", MAX, "return core(x) + 1")
    adjacent = custom("x == 63 || x == 64", 0, "return 1 / core(x)")
    exact = custom("x < 7", 0, "return 1 / core(x)")
    pairs = {
        "moved": (texts("moved"), lambda x, r: zero(6+r) if x == 0 else (x+x//2)//x),
        "late": (texts("late"), lambda x, r: zero(7+r) if x == 317 else 2-int(x//2 == 317)),
        "overflow": (overflow, lambda x, r: Trap("overflow", "6:8") if x == 1024 and not r else 2),
        "final": (final, lambda x, r: zero(6) if x == 2047 and not r else 1),
        "adjacent": (adjacent, lambda x, r: zero(6) if x in (63, 64) and not r else 1),
        "exact": (exact, lambda x, r: zero(6) if x < 7 and not r else 1),
    }
    for name, (src, reference) in pairs.items():
        raw = [s.encode() for s in src]
        outcomes = evaluate(raw, "output", "core", False)
        for rev, (values, n) in enumerate(outcomes):
            expected = [reference(x, rev) for x in DOMAIN]
            assert values == expected, name
            stopped = [x for x in DOMAIN if isinstance(expected[x], Trap)]
            assert n == 1 + sum(x < DOMAIN.stop-1 for x in stopped)
            single = run(src[rev], "output", stopped, single=True)
            for x in stopped:
                check(single[x], expected[x])
        code, result = summarize(*outcomes)
        assert code == 0 and result["x"] == next(x for x in DOMAIN if reference(x, 0) != reference(x, 1))
        yield dict(name=name, **result, outcomes=[digest(v) for v, _ in outcomes])

    # In between both revisions abort repeatedly. Check the first two separately.
    for rev, src in enumerate(texts("between")):
        single = run(src, "output", [0, 1], single=True)
        check(single[0], zero(2))
        check(single[1], zero(2 if rev else 6))
    for name, src in (("between", texts("between")), ("excess", custom("x < 8", 0, "return 1 / core(x)"))):
        code, result = inspect(*(s.encode() for s in src), run=True)
        assert code == 2 and result["status"] == "unknown" and "process limit" in result["reason"]
        assert "x" not in result and "changed" not in result
        yield dict(name=name, **result)


def generate(root):
    rows = list(series())
    extra = list(controls())
    assert len(rows) == 81 and len(extra) == 8
    if root:
        root.mkdir()
    verify_file(root or HERE, "matrix.csv", rows, bool(root))
    path = (root or HERE)/"controls.json"
    if root:
        with path.open("x") as f:
            print(json.dumps(extra, indent=2), file=f)
    assert json.loads(path.read_text()) == extra


def report(root):
    all_rows = read(root/"matrix.csv")
    print("process limit per revision", LIMIT)
    for chains in (False, True):
        group = [r for r in all_rows if (r["group"] == "chains") == chains]
        changed = sum(int(r["changed"]) > 0 for r in group)
        print("chains" if chains else "straight", "pairs", len(group), "differences", changed,
              "processes", sum(int(r["processes"]) for r in group),
              "additional finds vs", {m: changed-sum(int(r[m]) for r in group) for m in METHODS})
    for r in json.loads((root/"controls.json").read_text()):
        print(r["name"], r["status"], r.get("x"), r.get("changed"), r.get("processes"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--out", type=Path)
    action.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.out or args.verify:
        if not __debug__:
            parser.error("verification needs Python assertions")
        generate(args.out)
    report(args.out or HERE)
