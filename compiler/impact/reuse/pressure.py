"""Follow-up controlled counterexample. Default: read saved data."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import read, packed
from impact.guards.study import DOMAIN
from impact.returns.native import compiled, run
from impact.reuse.plan import analyze, select
from impact.transfer.study import request, verify_file
from trials.tasks import render

LIMITS = (2, 8, 16, 32, 64)


def sources(m):
    def make(decoy, n):
        target = (f"if x >= 500 && x < {500+m} {{ return {decoy} }}\n"
                  f"if x == 532 || x == 1064 {{ return {n} }}\nreturn x % 32 + 1")
        return render(dict(core=target, output="let v = core(x)\nreturn v / 16 + core(x / 2)"))
    return make("7", 7), make("6 + 1", 8)


def batches(a, b):
    p = analyze(a, b, "output", "core")
    assert not p.reason, p.reason
    result = []
    with compiled(a, "core") as old, compiled(b, "core") as new:
        for cap in LIMITS:
            for joint in (False, True):
                answers = {}

                def fetch(args):
                    assert len(set(args)) == len(args) == cap and not answers
                    answers.update(request(old, new, args))
                    return answers

                choice = select(p, cap, joint, fetch)
                result.append((cap, joint, choice, answers))
    return p, result


def measure(m):
    a, b = sources(m)
    plan, selected = batches(a, b)
    left, right = (run(src, "output", DOMAIN) for src in (a, b))

    def target(x, rev):
        if x in (532, 1064):
            return 7 + rev
        return 7 if x in range(500, 500+m) else (x & 31) + 1

    def output(x, rev):
        return (target(x, rev) >> 4) + target(x >> 1, rev)

    assert {x for x in DOMAIN if plan.delta.matches(x)} == {*range(500, 500+m), 532, 1064}
    assert all((left[x], right[x]) == (output(x, 0), output(x, 1)) for x in DOMAIN)
    changed = {x for x in DOMAIN if left[x] != right[x]}
    assert changed == {1064, 1065}
    for cap, joint, s, answers in selected:
        assert all(pair == (target(y, 0), target(y, 1)) for y, pair in answers.items())
        assert s.predictions == {x: (left[x], right[x]) for x in DOMAIN if x in answers and x//2 in answers}
        threshold = 3*m + (m+1)//2 + 3 if joint else m + 2
        assert set(s.visible) == changed.intersection(s.predictions)
        assert bool(s.visible) == (cap >= threshold), (m, cap, joint)
        assert len(set(s.xs)) == 3 and (not s.visible or s.xs[0] == 1064)
        yield dict(m=m, method="joint" if joint else "flat", cap=cap, threshold=threshold,
                   before=sha256(a.encode()).hexdigest(), after=sha256(b.encode()).hexdigest(),
                   arguments=packed(s.queries), evaluated=len(s.predictions), steps=s.steps,
                   visible=len(s.visible), forecast=int(bool(s.visible)), xs=packed(s.xs),
                   found1=int(s.xs[0] in changed), found3=int(not changed.isdisjoint(s.xs)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument("--out", type=Path)
    opts.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = args.out or HERE
    if args.out or args.verify:
        if not __debug__:
            parser.error("verification needs Python assertions")
        rows = [r for m in range(33) for r in measure(m)]
        if args.out:
            root.mkdir()
        verify_file(root, "pressure.csv", rows, bool(args.out))
    rows = read(root/"pressure.csv")
    for cap in LIMITS:
        for method in ("flat", "joint"):
            sel = [r for r in rows if int(r["cap"]) == cap and r["method"] == method]
            print(cap, method, {k: sum(int(r[k]) for r in sel) for k in ("forecast", "found1", "found3")})
