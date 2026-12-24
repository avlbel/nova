"""Caller response versus client-side projection. One process per source."""

from argparse import ArgumentParser
from collections import defaultdict
from hashlib import sha256
import os
from pathlib import Path
import tempfile
from time import perf_counter_ns

import refs_calls as calls
import refs_span_time as span
import refs_time as base

SEED = 2681
RECORD_SEED = 2711
KEYS = span.VARIANTS


def inputs():
    for i, (raw, answer) in enumerate(calls.frozen(), 1):
        yield f"call-{i}", raw.decode(), answer, "new"
    for name, text, answer, _ in span.unit_inputs():
        if name.startswith("pair-"):
            yield name, text, answer, "short"
    leaf = "fn g(a:&i32)->&i32{return a}\n"
    for name, body in (("typed", "let x:&i32=p\nreturn g(x)"), ("nested", "return g(g(p))"),
                       ("unknown", "return missing(p)"), ("arity", "return g(p,p)")):
        text = leaf + "fn f(p:&i32)->&i32{" + body + "}"
        yield name, text, calls.oracle(text), "outside"


def record_inputs():
    import record_roots_cases as records

    for i, (text, answer) in enumerate(records.directed(), 1):
        assert calls.oracle(text) == answer
        yield f"record-{i}", text, answer, "new"
    for name, text, answer, group in inputs():
        yield name, text, answer, "calls" if group == "new" else group
    for name, body in (("binding", "let q:&T=p\nreturn q"),
                       ("mutable", "var q=p\nreturn q"),
                       ("field", "return p.id"), ("loop", "loop{break}\nreturn p")):
        text = "struct T{id:i32}\nfn f(p:&T)->&T{" + body + "}"
        yield "record-" + name, text, calls.oracle(text), "outside"


def project(raw, status, name):
    # The client already knows the requested function of each fixed query.
    target = {"record-1": "choose", "record-11": "T2"}.get(name, "f")
    named = not name.startswith(("pair-", "record-"))
    return base.compact(raw, status, named=named, target=target)


def sample(root, tool, name):
    ns, retry, reply = base.measure(root, tool)
    if tool is None or retry:
        # Retain full bytes for checking and charge for projection.
        status, raw = reply[-1]
        start = perf_counter_ns()
        line = project(raw, status, name)
        elapsed = perf_counter_ns() - start
        reply[-1].append(line)
        if retry:
            retry += elapsed
        else:
            ns += elapsed
    return ns, retry, reply


def validate(name, item, source, answer, group):
    assert set(item) == {"sha256", *KEYS}
    assert item["sha256"] == sha256(source.encode()).hexdigest()
    reference, = item["python"]
    status, raw, projected = reference
    assert status == int(answer[0] != "ok")
    assert projected == project(raw, status, name)
    assert projected == base.refs.wire(answer)[1].decode(), name
    for key in KEYS[1:]:
        skip = group == "outside" or (group == "new" and key.startswith("old-"))
        rc, data = base.refs.wire("profile" if skip else answer)
        expected = [[rc, data.decode()]] + ([reference] if skip else [])
        assert item[key] == expected, (name, key, item[key][0][1][:200])


def report(save, rounds, records=False):
    rows = list(record_inputs() if records else inputs())
    seed = RECORD_SEED if records else SEED
    timings, meta = base.read_run(save, rounds, KEYS, seed, rows, validate)
    assert meta["cpu"] == [0]
    assert set(meta["binaries"]) == set(meta["bytes"]) == set(KEYS[1:])
    for key in KEYS[1:]:
        assert len(bytes.fromhex(meta["binaries"][key])) == 32 and meta["bytes"][key] > 0
    groups = defaultdict(list)
    for name, _, _, group in rows:
        groups[group].append(name)
    expected = ({"new": 11, "calls": 48, "short": 56, "outside": 8} if records
                else {"new": 48, "short": 56, "outside": 4})
    assert {g: len(v) for g, v in groups.items()} == expected
    return span.summarize(timings, groups, meta)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--tools", nargs=4, type=Path)
    opt.add_argument("--small", action="store_true")
    opt.add_argument("--records", action="store_true")
    args = opt.parse_args()
    if bool(args.tools) != bool(args.new):
        opt.error("supply --tools OLD_GCC OLD_CLANG NEW_GCC NEW_CLANG only with --new")
    rounds = 1 if args.small else span.ROUNDS
    if args.new:
        assert sorted(os.sched_getaffinity(0)) == [0]
        with tempfile.TemporaryDirectory() as work:
            base.run(Path(work), args.new, args.tools, rounds, variants=KEYS,
                     seed=RECORD_SEED if args.records else SEED,
                     corpus=record_inputs if args.records else inputs,
                     check=validate, sample=sample)
    failed = report(args.new or args.match, rounds, args.records)
    if args.records and not args.small and failed:
        raise SystemExit("threshold failure")


if __name__ == "__main__":
    main()
