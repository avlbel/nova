"""Audit all adjacent while pairs separately from actual first-match selection."""
import argparse
import csv
import hashlib
import subprocess as sp
import sys
from collections import Counter
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import flow01
import lookup01
from ir01 import IR, optimize
from nova01 import Compiler, Error
from propagate01 import Output
from versus_c.count.measure import write
from versus_c.parity.samples import competition, mutations, replay
from versus_c.stream.survey import corpus

MODES = {"ir": {}, "lookup": {"fuse_lookup": True}, "stream": {"stream": True}}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def sources():
    texts = {(g, k): src for g, k, src in corpus()}
    with (HERE.parent / "stream/survey.csv").open() as f:
        for old in csv.DictReader(f):
            group, key = old["group"], old["source"]
            yield group, key, texts[group, key], old
    for name, src in mutations():
        yield "mutation", name, src, None
    for name, first, filtered in [("filter_first", True, True), ("filter_last", False, True),
                                  ("two_sums", True, False)]:
        yield "competition", name, competition(first, filtered), None


def audit_calls(src, mode):
    # This profile is never enabled in the timing series.
    tracked = {fn.__code__: fn.__qualname__ for fn in
               (IR.__init__, Output.checked_function, lookup01.select, flow01.plan)}
    seen = Counter()

    def profile(frame, event, arg):
        if event == "call" and frame.f_code in tracked:
            seen[tracked[frame.f_code]] += 1

    saved = sys.getprofile()
    try:
        sys.setprofile(profile)
        c, graphs = optimize(src, **MODES[mode])
        code = c.build(True)
    finally:
        sys.setprofile(saved)
    n = len(graphs)
    calls = [seen[fn] for fn in tracked.values()]
    assert calls == [n, n, n if mode == "lookup" else 0, n if mode == "stream" else 0]
    return c, graphs, code, calls


def signature(p):
    if p is None:
        return "-"
    a, b, plan = p
    reads = ",".join(v.site for v in plan.reads)
    guards = " && ".join(plan.guards)
    return (f"{a.site}/{b.site} {plan.buffer.tag} {plan.extent} reads={reads} "
            f"filter={int(plan.filtered)} reset={int(bool(plan.reset))} guards={guards or '-'}")


def candidates(ir, narrow, general):
    for region in ir.regions:
        block = [ir.ops[k] for k in region]
        for x, y in pairwise(k for k, v in enumerate(block) if v.op == "while"):
            a, b = block[x], block[y]
            middle = block[x+1:y]
            old = new = None
            reason = "intervening code"
            if all(lookup01.literal_var(ir, r) for r in middle):
                try:
                    old = lookup01.recognize(ir, a, b)
                    reason = "accept"
                except lookup01.Unknown as exc:
                    trace = exc.__traceback__
                    while trace.tb_next.tb_next:
                        trace = trace.tb_next
                    reason = f"{trace.tb_frame.f_code.co_name}:{trace.tb_lineno}"
            try:
                new = flow01.analyze(ir, a, b, middle)
                keep = "accept"
            except flow01.Keep as exc:
                keep = str(exc)
            if old:
                assert old == new
            chosen = [int(bool(p and p[0].id == a.id and p[1].id == b.id)) for p in (narrow, general)]
            yield a.site, b.site, reason, keep, *chosen


def checks(c, ir, name):
    plan = c.plans[name]
    return [(v.id, v.site, kind) for kind, sites in (("overflow", plan.safe), ("index", plan.indices))
            for v in ir.ops if ir.sites.get(v.id) in sites]


def survey(syntax=False):
    units, functions, pairs, calls = [], [], [], []
    for group, key, src, old in sources():
        unit = [group, key, sha(src)]
        try:
            Compiler(src, compact=False).build(True)
        except Error as exc:
            assert old and old["base"] == exc.code
            for flags in MODES.values():
                try:
                    optimize(src, **flags)
                except Error as other:
                    assert str(exc) == str(other)
                else:
                    raise AssertionError(key)
            units.append([*unit, str(exc), 0, 0, 0, 0, 0, 0])
            continue
        modes = {m: audit_calls(src, m) for m in MODES}
        for m, (_, _, code, counts) in modes.items():
            calls.append([group, key, m, *counts])
            if syntax:
                for cc in ("gcc", "clang"):
                    sp.run([cc, "-std=c11", "-x", "c", "-fsyntax-only", "-"],
                           input=code, text=True, check=True)
        c, graphs, narrow_code, _ = modes["lookup"]
        other, general, general_code, _ = modes["stream"]
        assert narrow_code == replay(src, c, graphs), key
        totals = [sum(v["fused"] for v in comp.trace.values()) for comp in (c, other)]
        if old:
            assert old["base"] == "ok" and [len(graphs), *totals] == [
                int(old[k]) for k in ("functions", "lookup", "stream")], key
        units.append([*unit, "ok", len(graphs), *totals, *(len(v[2].encode()) for v in modes.values())])
        for name, ir in graphs.items():
            narrow = lookup01.select(ir)
            broad = general[name].pipeline
            assert bool(narrow) == c.trace[name]["fused"]
            assert bool(broad) == other.trace[name]["fused"]
            sites = checks(c, ir, name)
            for comp, gs, _, _ in modes.values():
                assert sites == checks(comp, gs[name], name)
                assert {k: v for k, v in c.trace[name].items() if k != "fused"} == {
                    k: v for k, v in comp.trace[name].items() if k != "fused"}
            body = [v[0].done[name] for v in modes.values()]
            status = ("same" if narrow else "none") if signature(narrow) == signature(broad) else (
                "different" if narrow else "extra")
            assert (body[1] == body[2]) == (status in ("same", "none"))
            functions.append([group, key, name, sha(body[0]), status, signature(narrow), signature(broad),
                              c.trace[name]["storage_bits"] or "-", str(sites),
                              *(len(s.encode()) for s in body)])
            pairs.extend([group, key, name, *row] for row in candidates(ir, narrow, broad))
    return {
        "units": ("group source sha256 status functions lookup stream ir_bytes lookup_bytes stream_bytes", units),
        "functions": ("group source name ir_sha256 status lookup stream bits sites ir_bytes lookup_bytes stream_bytes", functions),
        "pairs": ("group source name first second lookup stream lookup_selected stream_selected", pairs),
        "calls": ("group source mode ir output select plan", calls),
    }


def verify(root, save=False):
    for name, (fields, rows) in survey(save).items():
        path = root / (name + ".csv")
        if save:
            write(path, fields, rows)
        with path.open() as f:
            assert list(csv.reader(f)) == [fields.split()] + [list(map(str, row)) for row in rows], name
        print(name, len(rows))
        if name == "functions":
            for group in dict.fromkeys(r[0] for r in rows):
                batch = [r for r in rows if r[0] == group]
                print(group, len(batch), Counter(r[4] for r in batch))
        if name == "pairs":
            print(Counter((a == "accept", b == "accept") for *_, a, b, x, y in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    if args.save:
        args.save.mkdir()
    verify(args.save or HERE, bool(args.save))
