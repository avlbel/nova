"""Cross-check all five fixed orders. Reading tables never compiles or rewrites them."""
import argparse
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import read
from impact.guards.study import DOMAIN
from impact.mixture.cases import corpus, manifest, NOISE
from impact.reuse.trace import verify_trace
from impact.staged.order import METHODS
from impact.staged.study import batches, validate
from impact.transfer.study import verify_file

LIMITS = (2, 8, 16, 32, 64)
COUNT = 1024
CHECKSUMS = {
    "staged/order.py": "7dcf4305526cd73941c4e8ecd726963b3a42d8029ba3609f98f4e420ad6c401f",
    "reuse/plan.py": "587c292adbe954805ee6fa8bdb23b44dfc88534ebe00a9f108d2977937d046bc",
    "delta/conditions.py": "611f202c58c6b5b82691533131df1fc36fbac706a69062db9362de4a32a52ef1",
    "guards/extract.py": "32129132f0ad92dc10a7b2ef77498597040368e16d943051650d2e44b2deecf2",
    "checked.py": "a0172fe5a6de5f9bccbc264d8685b824a356363185592cdecaf93dee52547a86",
}


def selected(start, stop):
    if not 0 <= start < stop <= COUNT:
        raise ValueError("need a nonempty slice in 0..1023")
    return list(corpus())[start:stop]


def verify_inputs():
    for path, digest in CHECKSUMS.items():
        assert sha256((HERE.parent/path).read_bytes()).hexdigest() == digest, path
    verify_file(HERE, "manifest.csv", list(manifest()))


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def verify_plans():
    """Fingerprint from b7d3e4e, before the optional batch front end."""
    from impact.reuse.plan import analyze
    verify_inputs()
    rows = []
    for case in corpus():
        plan = analyze(*case.sources())
        assert not plan.reason
        rows.append((case.number, plan.summary(), plan.delta.summary()))
    assert len(rows) == COUNT
    assert digest(rows) == "9e944b3647489144e58979e5d48ba4f4ad05f961b60fb5b7ac914da55fdfccd2"


def measure(case):
    src = case.sources()
    # The selector receives only the revisions, interface and limits.
    plan, orders = batches(*src, limits=LIMITS)
    rows = validate(str(case.number), src, case.reference, plan, orders)
    traces = [verify_trace(s, partial(case.reference, rev=rev), p)
              for rev, (s, p) in enumerate(zip(src[:2], (plan.before, plan.after)))]
    assert traces[0] == traces[1]
    args = {a for x in DOMAIN for a in case.reference(x, 0)[2]}
    changed = {a for a in args if case.value(a, 0) != case.value(a, 1)}
    assert changed and all(plan.delta.matches(a) for a in changed)
    assert all(r["observed"] == rows[0]["observed"] for r in rows)
    task = dict(number=case.number, family=case.family, shape=case.shape, noise=case.noise,
                reachable=len(args), changed=len(changed), candidates=rows[0]["candidates"],
                observed=rows[0]["observed"], calls_per_version=traces[0]["calls"],
                trace_sha256=traces[0]["sha256"], orders_sha256=digest(rows))
    results = []
    for cap in LIMITS:
        part = {r["method"]: r for r in rows if r["cap"] == cap}
        assert tuple(part) == METHODS
        assert all(r["queries"] == min(cap, len(args)) for r in part.values())
        row = dict(number=case.number, cap=cap, queries=min(cap, len(args)))
        for method, r in part.items():
            for field in ("batches", "first", "outside", "evaluated", "steps", "visible",
                          "forecast", "found1", "found3"):
                row[method+"_"+field] = r[field]
        results.append(row)
    return task, results, rows


def generate(cases, root, example=False):
    if not __debug__:
        raise ValueError("verification needs Python assertions")
    verify_inputs()
    tasks, results = [], []
    for i, case in enumerate(cases, 1):
        info, grouped, rows = measure(case)
        tasks.append(info)
        results.extend(grouped)
        if example:
            print(json.dumps(rows, indent=2))
        if i % 32 == 0:
            print(f"checked {i}/{len(cases)}", file=sys.stderr, flush=True)
    if root:
        root.mkdir()
    for filename, records in (("tasks.csv", tasks), ("matrix.csv", results)):
        if root:
            verify_file(root, filename, records, True)
        else:
            ids = {c.number for c in cases}
            saved = [r for r in read(HERE/filename) if int(r["number"]) in ids]
            assert saved == [{k: str(v) for k, v in r.items()} for r in records], filename


def summary(root):
    tasks = {int(r["number"]): r for r in read(root/"tasks.csv")}
    rows = read(root/"matrix.csv")
    assert len(rows) == len(tasks)*len(LIMITS)
    for n, task in tasks.items():
        before = tasks.get(n-n%4)
        if before:
            assert all(task[k] == before[k] for k in (
                "family", "shape", "changed", "observed", "trace_sha256", "reachable"))
    for cap in LIMITS:
        part = {int(r["number"]): r for r in rows if int(r["cap"]) == cap}
        assert part.keys() == tasks.keys()
        print("cap", cap, "forecast/found1/found3/second", *METHODS)
        for group in ("total", *NOISE):
            ids = {n for n, task in tasks.items() if group == "total" or task["noise"] == group}
            observed = sum(int(tasks[n]["observed"]) > 0 for n in ids)
            def scores(m):
                counts = [sum(int(part[n][m+"_"+k]) for n in ids)
                          for k in ("forecast", "found1", "found3", "batches")]
                counts[-1] -= len(ids)
                return "/".join(map(str, counts))
            print(group, len(ids), observed, *(scores(m) for m in METHODS))
        def hits(m):
            return {n for n, r in part.items() if int(r[m+"_forecast"])}
        for m in (*METHODS[:-1], "union"):
            h = hits(m) if m != "union" else set.union(*(hits(k) for k in METHODS[:3]))
            print("split vs", m, "gains", len(hits("split")-h), "losses", len(h-hits("split")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--out", type=Path)
    action.add_argument("--verify", action="store_true")
    action.add_argument("--example", type=int)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--stop", type=int, default=COUNT)
    opts = parser.parse_args()
    if opts.example is not None:
        generate(selected(opts.example, opts.example+1), None, True)
    elif opts.out or opts.verify:
        generate(selected(opts.start, opts.stop), opts.out)
        if opts.out or (opts.start, opts.stop) == (0, COUNT):
            summary(opts.out or HERE)
    elif (opts.start, opts.stop) != (0, COUNT):
        parser.error("slicing requires --verify or --out")
    else:
        summary(HERE)
