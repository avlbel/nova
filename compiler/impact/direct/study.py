"""Direct consumer probes without target answers. --out regenerates in a fresh directory."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import read, packed
from impact.guards.study import DOMAIN
from impact.mixture.study import selected, verify_inputs, COUNT, LIMITS
from impact.returns.native import run
from impact.reuse.plan import analyze
from impact.transfer.study import verify_file

DIRECT = ("scan", "first", "spread")


def orders(plan):
    """No calls, labels or case-specific metadata. Keep all repeated tuples in the tail."""
    if plan.reason:
        raise ValueError(plan.reason)
    calls = [tuple(e.value(x) for e in plan.before.arguments) for x in DOMAIN]
    candidates = {a for a in {a for args in calls for a in args} if plan.delta.matches(a)}
    preferred, reserve, fresh = [], [], []
    covered = set()
    for x, args in enumerate(calls):
        active = candidates.intersection(args)
        if not active:
            reserve.append(x)
            continue
        preferred.append(x)
        if active - covered:
            fresh.append(x)
            covered.update(active)
    seen = {calls[x] for x in fresh}
    different = []
    for x in preferred:
        if calls[x] not in seen:
            different.append(x)
            seen.add(calls[x])
    front = set(fresh + different)
    rest = [x for x in preferred if x not in front]
    return dict(scan=list(DOMAIN), first=preferred+reserve, spread=fresh+different+rest+reserve)


def measure(case):
    a, b, entry, target = case.sources()
    p = analyze(a, b, entry, target)
    lists = orders(p)
    assert len(p.before.arguments) == len(p.after.arguments) == 2
    assert all(sorted(xs) == list(DOMAIN) for xs in lists.values())
    left, right = (run(src, entry, DOMAIN) for src in (a, b))
    for x in DOMAIN:
        assert (left[x], right[x]) == tuple(case.reference(x, rev)[1] for rev in (0, 1))
    changed = {x for x in DOMAIN if left[x] != right[x]}
    record = dict(number=case.number, observed=len(changed))
    for method, xs in lists.items():
        rank = next((i for i, x in enumerate(xs, 1) if x in changed), 0)
        record[method+"_rank"] = rank
        record[method+"_x"] = xs[rank-1] if rank else ""
        record[method+"_sha256"] = sha256(packed(xs).encode()).hexdigest()
    return record


def generate(cases, root):
    verify_inputs()
    records = []
    for i, case in enumerate(cases, 1):
        records.append(measure(case))
        if i % 64 == 0:
            print(f"checked {i}/{len(cases)}", file=sys.stderr, flush=True)
    if root:
        root.mkdir()
        verify_file(root, "ranks.csv", records, True)
    else:
        ids = {case.number for case in cases}
        saved = [r for r in read(HERE/"ranks.csv") if int(r["number"]) in ids]
        assert saved == [{k: str(v) for k, v in r.items()} for r in records]


def join():
    verify_inputs()
    ranks = {int(r["number"]): r for r in read(HERE/"ranks.csv")}
    tasks = {int(r["number"]): r for r in read(HERE.parent/"mixture"/"tasks.csv")}
    matrix = read(HERE.parent/"mixture"/"matrix.csv")
    assert set(ranks) == set(tasks) == set(range(COUNT))
    assert len(matrix) == COUNT*len(LIMITS)
    for n, t in tasks.items():
        assert int(t["calls_per_version"]) == 2 * len(DOMAIN) * 2
        assert t["observed"] == ranks[n]["observed"]
        for m in DIRECT:
            assert bool(int(t["observed"])) == bool(int(ranks[n][m+"_rank"]))
    for r in matrix:
        assert int(r["queries"]) == int(r["cap"])
    return ranks, tasks, matrix


def direct_hits(ranks, method, probes):
    return {i for i, r in ranks.items() if 0 < int(r[method+"_rank"]) <= probes}


def report():
    ranks, tasks, matrix = join()
    print("pairs", len(ranks), "changes", sum(bool(int(t["observed"])) for t in tasks.values()))
    for n in (1, 3):
        print("probes", n, "direct", {m: len(direct_hits(ranks, m, n)) for m in DIRECT})
        for cap in LIMITS:
            split = {int(r["number"]) for r in matrix if int(r["cap"]) == cap and int(r[f"split_found{n}"])}
            probes = cap//2+n
            print("cap", cap, "split", len(split), "direct probes", probes)
            for m in DIRECT:
                h = direct_hits(ranks, m, probes)
                print(" ", m, len(h), "direct gains", len(h-split), "losses", len(split-h))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--out", type=Path)
    action.add_argument("--verify", action="store_true")
    action.add_argument("--example", type=int)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--stop", type=int, default=COUNT)
    opts = parser.parse_args()
    if not __debug__:
        parser.error("verification needs Python assertions")
    if opts.example is not None:
        case = selected(opts.example, opts.example+1)[0]
        record = read(HERE/"ranks.csv")[case.number]
        for name, xs in orders(analyze(*case.sources())).items():
            assert sha256(packed(xs).encode()).hexdigest() == record[name+"_sha256"]
            print(name, "rank", record[name+"_rank"], "x", record[name+"_x"], "order", *xs)
    elif opts.out or opts.verify:
        generate(selected(opts.start, opts.stop), opts.out)
    elif (opts.start, opts.stop) != (0, COUNT):
        parser.error("slicing requires --verify or --out")
    else:
        report()
