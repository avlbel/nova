"""Evaluate the #78 fallback. Read the stored table unless regeneration is requested."""
import argparse
from dataclasses import dataclass
from functools import partial
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import read, packed
from impact.budget.sampling import Selection
from impact.delta import cases as delta_cases
from impact.delta.conditions import compare
from impact.delta.study import hinted
from impact.guards.study import DOMAIN
from impact.paths import cases as previous
from impact.returns.effects import analyze, choose, predict
from impact.returns.native import compiled, run
from impact.reuse import cases, plan
from impact.reuse.trace import traps, verify_trace
from impact.transfer import cases as transfer
from impact.transfer.study import CAP, request, verify_file

MAIN = ("both", "single", "flat", "joint", "extended", "complete")
EXTRA = ("flat1", "joint1", "flat2", "joint2")


@dataclass
class Batch:
    selection: Selection
    data: dict
    summary: dict
    added: bool
    guards: int


def base_full(base, fetch):
    known = not base.before.reason
    args = {x: base.before.argument_at(x) for x in DOMAIN} if known else {}
    extra = set(args.values()).difference(DOMAIN, {None})
    values = fetch([*DOMAIN, *sorted(extra)])
    xs, stats = choose(base, values)
    predictions = {x: predict(base, x, values)[0] for x, a in args.items() if a is not None}
    visible = [x for x, (v, w) in predictions.items() if v != w]
    assert len(visible) == stats["visible"]
    return Batch(Selection("complete" if known else "unknown", None, list(values), predictions,
                           stats["steps"], visible, xs), values, base.summary(), False, 0)


def batches(a, b, entry, target):
    """Only sources and entry points. No case parameters or executable consumer."""
    base = analyze(a, b, entry, target, offsets=True, bindings=True)
    delta = compare(a, b, target)
    extension = plan.analyze(a, b, entry, target) if base.before.reason else None
    enabled = extension is not None and not extension.reason
    chosen = {}
    with compiled(a, target) as old, compiled(b, target) as new:
        fetch = partial(request, old, new)

        def extra(cap, joint):
            data = {}

            def query(args):
                assert not data and len(set(args)) == len(args)
                if cap is not None:
                    assert len(args) <= cap
                data.update(fetch(args))
                return data

            s = plan.select(extension, cap, joint, query)
            assert s.queries == list(data)
            if cap is not None:
                assert len(data) == min(s.reachable, cap)
            else:
                assert s.coverage == "complete"
            # Report guard terms tested for the one candidate pass over distinct arguments.
            guards = 0
            if cap is not None:
                args = {e.value(x) for x in DOMAIN for e in extension.before.arguments}
                guards = sum(delta.probe(arg)[1] for arg in args)
            return Batch(s, data, extension.summary(), True, guards)

        s, data, stats = hinted(base, delta, old, new, True)
        chosen["both"] = Batch(s, data, base.summary(), False, stats["guards"])
        chosen["single"] = chosen["flat"] = chosen["joint"] = chosen["both"]
        if enabled:
            chosen["flat"] = extra(CAP, False)
            chosen["joint"] = extra(CAP, True)
            if len(extension.before.arguments) == 1:
                chosen["single"] = chosen["flat"]
            for cap in (1, 2):
                for joint in (False, True):
                    chosen[("joint" if joint else "flat")+str(cap)] = extra(cap, joint)
        chosen["extended"] = base_full(base, fetch)
        chosen["complete"] = extra(None, False) if enabled else chosen["extended"]
    return chosen, extension


def measure(group, name, src, reference, enc):
    choices, extension = batches(*src)
    a, b, entry, target = src
    # Ground truth and instrumented copies are deliberately unavailable to batches().
    left, right = (run(s, entry, DOMAIN) for s in (a, b))
    changed = {x for x in DOMAIN if left[x] != right[x]}
    enabled = choices["joint"].added
    assert enabled == (name in {"repeat", "double"} if group == "paths" else name not in cases.NEGATIVE)
    evidence = dict(base=choices["both"].summary, extra=extension.summary() if extension else None)
    programs = (extension.before, extension.after) if enabled else (None, None)
    evidence["trace"] = [verify_trace(s, partial(reference, rev=rev), p)
                         for rev, (s, p) in enumerate(zip((a, b), programs))]
    traces = {}
    for x in DOMAIN:
        v, w = reference(x, 0), reference(x, 1)
        assert (v[1], w[1]) == (left[x], right[x]), (name, x)
        if enabled:
            assert v[2] == w[2]
            traces[x] = v[2]
    all_args = {arg for args in traces.values() for arg in args}
    if enabled:
        assert set(choices["complete"].data) == set(DOMAIN) | all_args
    rows = []
    for mode, batch in choices.items():
        s = batch.selection
        for arg, pair in batch.data.items():
            assert pair == tuple(reference(arg, rev)[0] for rev in (0, 1))
        if batch.added:
            assert s.reachable == len(all_args)
            expected = {x for x, args in traces.items() if all(a in batch.data for a in args)}
            assert set(s.predictions) == expected
        assert all(pair == (left[x], right[x]) for x, pair in s.predictions.items())
        assert set(s.visible) == changed.intersection(s.predictions)
        assert len(set(s.xs)) == 3 and all(x in DOMAIN for x in s.xs)
        assert not s.visible or s.xs[0] in changed
        outside = [a for a in s.queries if a not in DOMAIN]
        full = mode in ("extended", "complete")
        payload = json.dumps(batch.summary, separators=(",", ":"))
        rows.append(dict(group=group, name=name, method=mode, added=int(batch.added),
                         observed=len(changed), coverage=s.coverage, queries=len(s.queries),
                         outside=len(outside), arguments=("0..2047 " + packed(outside)).strip()
                         if full else packed(s.queries), guards=batch.guards,
                         evaluated=len(s.predictions), steps=s.steps, tokens=len(enc.encode(payload)),
                         visible=len(s.visible), forecast=int(bool(s.visible)), xs=packed(s.xs),
                         found1=int(s.xs[0] in changed), found3=int(not changed.isdisjoint(s.xs))))
    return rows, evidence


def legacy(name, x, rev):
    v, out, actual = previous.reference(name, x, rev)
    return v, out, (x, x//2) if name == "double" else (actual,)


def generate():
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    prior = {(r["name"], r["method"]): r for r in read(HERE.parent/"paths"/"matrix.csv")}
    for folder, mod in (("transfer", transfer), ("delta", delta_cases),
                        ("paths", previous), ("reuse", cases)):
        verify_file(HERE.parent/folder, "manifest.csv", list(mod.manifest()))
    for src in [transfer.sources(*c) for c in transfer.corpus()] + [
            delta_cases.sources(n) for n in delta_cases.CASES]:
        assert not analyze(*src, offsets=True, bindings=True).before.reason
    rows, evidence = [], {}
    for group, mod, ref in [("paths", previous, legacy), ("new", cases, cases.reference)]:
        for name in mod.CASES:
            batch, evidence[name] = measure(group, name, mod.sources(name), partial(ref, name), enc)
            if group == "paths":
                for r in batch:
                    if r["method"] in ("both", "extended"):
                        saved = prior[name, r["method"]]
                        assert saved["group"] == "new"
                        fields = (saved.keys() & r.keys()) - {"group"}
                        assert all(str(r[k]) == saved[k] for k in fields), name
            rows.extend(batch)
    return rows, evidence, traps()


def report(rows):
    for group in ("paths", "new"):
        part = [r for r in rows if r["group"] == group]
        print(group, "changes", sum(int(r["observed"]) > 0 for r in part if r["method"] == "both"))
        for mode in MAIN + EXTRA:
            sel = [r for r in part if r["method"] == mode]
            print(mode, "pairs", len(sel), "unknown", sum(r["coverage"] == "unknown" for r in sel),
                  {k: sum(int(r[k]) for r in sel) for k in (
                      "forecast", "found1", "found3", "queries", "outside", "guards",
                      "evaluated", "steps", "tokens")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument("--out", type=Path)
    opts.add_argument("--verify", action="store_true")
    opts.add_argument("--example")
    args = parser.parse_args()
    root = args.out or HERE
    if args.example:
        data = json.loads((root/"evidence.json").read_text())
        if args.example not in data:
            parser.error("available: " + ", ".join(data))
        print(json.dumps(data[args.example], indent=2))
        sys.exit(0)
    if args.out or args.verify:
        if not __debug__:
            parser.error("verification needs Python assertions")
        rows, evidence, stops = generate()
        if args.out:
            root.mkdir()
        verify_file(root, "matrix.csv", rows, bool(args.out))
        for filename, obj in (("evidence.json", evidence), ("traps.json", stops)):
            payload = json.dumps(obj, indent=2)+"\n"
            if args.out:
                with (root/filename).open("x") as f:
                    f.write(payload)
            assert (root/filename).read_text() == payload
    report(read(root/"matrix.csv"))
