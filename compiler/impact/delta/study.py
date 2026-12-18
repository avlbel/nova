"""Reproduce the target-difference experiment. Default mode reads published CSV only."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import packed, read
from impact.delta import cases
from impact.delta.conditions import compare
from impact.delta.selection import rank
from impact.delta.traps import verify as traps
from impact.guards.study import DOMAIN
from impact.returns.effects import analyze, choose, predict
from impact.returns.native import compiled, run
from impact.transfer import cases as prior
from impact.transfer.study import CAP, limited, request, verify_file

METHODS = ("scan", "priority", "hint", "combined", "full")


def hinted(effects, delta, old, new, priority):
    supplied = {}

    def fetch(args):
        assert not supplied and len(set(args)) == len(args) <= CAP
        supplied.update(request(old, new, args))
        return supplied

    selection, stats = rank(effects, delta, fetch, CAP, priority)
    assert selection.queries == list(supplied)
    return selection, supplied, stats


def select_batches(a, b, entry, target):
    """No case metadata, reference formulas, full target table or consumer outcomes."""
    effects = analyze(a, b, entry, target)
    delta = compare(a, b, target)
    orders = {}
    with compiled(a, target) as old, compiled(b, target) as new:
        for method in ("scan", "priority"):
            s, data, checks = limited(effects, old, new, method)
            orders[method] = s, data, dict(checks=checks)
        for method in ("hint", "combined"):
            orders[method] = hinted(effects, delta, old, new, method == "combined")
        # Freeze the restricted orders before obtaining the full target table.
        full = request(old, new, DOMAIN)
    baseline, counts = choose(effects, full)
    return effects, delta, orders, full, baseline, counts


def measure(name, source, reference, encoder):
    a, b, entry, target = source
    effects, delta, orders, full, baseline, counts = select_batches(*source)
    # All consumer probes have been fixed. Check against ordinary Nova-generated C.
    left, right = (run(src, entry, DOMAIN) for src in (a, b))
    known = not effects.before.reason
    changed = {x for x in DOMAIN if left[x] != right[x]}
    direct = {x for x, (v, w) in full.items() if v != w}
    arguments = {}
    for x in DOMAIN:
        v, w = full[x]
        old, new = (reference(x, rev) for rev in (0, 1))
        assert old[:2] == (v, left[x]) and new[:2] == (w, right[x]), (name, x)
        if known:
            arg = effects.before.argument_at(x)
            assert arg == old[2] == new[2]
            if arg is not None:
                arguments[x] = arg
                assert predict(effects, x, full)[0] == (left[x], right[x])
    if known:
        assert counts["visible"] == len(changed) and changed <= arguments.keys()
    artifact = delta.summary()
    payload = json.dumps(artifact, separators=(",", ":"))
    hint = dict(name=name, target="unknown" if delta.reason else "known",
                consumer="known" if known else "unknown", changed=len(direct), observed=len(changed),
                regions="", candidates="", extra="", size=len(payload.encode()), tokens=len(encoder.encode(payload)))
    if not delta.reason:
        possible = {arg for arg in DOMAIN if delta.matches(arg)}
        assert direct <= possible, (name, direct - possible)
        hint.update(regions=len(delta.regions), candidates=len(possible), extra=len(possible - direct))

    rows = []
    for method in METHODS:
        if method == "full":
            xs, args, stats = baseline, DOMAIN, dict(checks=0)
            coverage = "complete" if known else "unknown"
            visible, evaluated, steps = counts["visible"], counts["calls"], counts["steps"]
        else:
            s, data, stats = orders[method]
            xs, args, coverage = s.xs, s.queries, s.coverage
            assert len(args) == CAP and data == {arg: full[arg] for arg in args}
            checked = {x for x, arg in arguments.items() if arg in data}
            assert s.predictions == {x: (left[x], right[x]) for x in checked}
            assert set(s.visible) == changed & checked
            visible, evaluated, steps = len(s.visible), len(checked), s.steps
            if method in ("hint", "combined"):
                original = orders["priority" if method == "combined" else "scan"][0]
                if not known or delta.reason:
                    assert s == original and stats["tested"] == 0
                else:
                    reachable = set(arguments.values())
                    assert stats["tested"] == len(reachable)
                    assert stats["candidates"] == len(possible & reachable)
                    assert len(possible.intersection(args)) == min(CAP, stats["candidates"])
        assert len(set(xs)) == 3 and all(x in DOMAIN for x in xs)
        assert not visible or xs[0] in changed
        rows.append(dict(name=name, method=method, observed=len(changed), coverage=coverage,
                         queries=len(args), arguments=packed(args) if method != "full" else "0..2047",
                         checks=stats["checks"], tested=stats.get("tested", 0),
                         candidates=stats.get("candidates", ""), guards=stats.get("guards", 0),
                         evaluated=evaluated, steps=steps, visible=visible, forecast=int(bool(visible)),
                         xs=packed(xs), found1=int(xs[0] in changed), found3=int(not changed.isdisjoint(xs))))
    return rows, hint, dict(delta=artifact, consumer_refusal=effects.before.reason)


def series():
    from functools import partial
    import tiktoken
    encoder = tiktoken.get_encoding("o200k_base")
    prior_root = HERE.parent/"transfer"
    verify_file(prior_root, "manifest.csv", list(prior.manifest()))
    verify_file(HERE, "manifest.csv", list(cases.manifest()))
    published = {(r["family"], int(r["k"]), int(r["delta"]), r["method"]): r
                 for r in read(prior_root/"matrix.csv")}
    for case in prior.corpus():
        name = "/".join(map(str, case))
        rows, hint, artifact = measure(name, prior.sources(*case), partial(prior.reference, *case), encoder)
        for row in rows:
            if row["method"] in ("scan", "priority", "full"):
                saved = published[(*case, row["method"])]
                assert all(str(row[k]) == saved[k] for k in saved.keys() & row.keys()), name
        yield rows, hint, artifact
    for name in cases.CASES:
        yield measure(name, cases.sources(name), partial(cases.reference, name), encoder)


def report(rows, hints):
    def total(part, key):
        return sum(int(r[key] or 0) for r in part)

    for label, previous in (("transfer", True), ("controls", False)):
        part = [r for r in hints if ("/" in r["name"]) == previous]
        names = {r["name"] for r in part}
        print(label, len(names), "pairs,", sum(int(r["observed"]) > 0 for r in part), "regressions")
        print("target known", sum(r["target"] == "known" for r in part),
              "consumer known", sum(r["consumer"] == "known" for r in part),
              {k: total(part, k) for k in ("changed", "candidates", "extra", "size", "tokens")})
        hits = {}
        for m in METHODS:
            group = [r for r in rows if r["name"] in names and r["method"] == m]
            hits[m] = {r["name"] for r in group if int(r["forecast"])}
            print(m, {k: total(group, k) for k in ("forecast", "found1", "found3", "queries",
                                                 "checks", "tested", "candidates", "guards", "evaluated", "steps")})
        print("vs priority: gains", len(hits["combined"]-hits["priority"]),
              "losses", len(hits["priority"]-hits["combined"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group()
    args.add_argument("--out", type=Path)
    args.add_argument("--verify", action="store_true")
    args.add_argument("--example", choices=cases.CASES)
    opts = parser.parse_args()
    root = opts.out or HERE
    if opts.example:
        print(json.dumps(json.loads((HERE/"evidence.json").read_text())[opts.example], indent=2))
        sys.exit(0)
    if opts.out or opts.verify:
        if not __debug__:
            parser.error("verification needs Python assertions")
        rows, hints, evidence = [], [], {}
        for batch, hint, artifact in series():
            rows.extend(batch)
            hints.append(hint)
            evidence[hint["name"]] = artifact
        stops = traps()
        if opts.out:
            root.mkdir()
        verify_file(root, "matrix.csv", rows, bool(opts.out))
        verify_file(root, "hints.csv", hints, bool(opts.out))
        for filename, obj in (("evidence.json", evidence), ("traps.json", stops)):
            if opts.out:
                with (root/filename).open("x") as f:
                    f.write(json.dumps(obj, indent=2)+"\n")
            assert json.loads((root/filename).read_text()) == obj
    report(read(root/"matrix.csv"), read(root/"hints.csv"))
