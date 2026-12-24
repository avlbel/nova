"""Check conditional local links and a private semantic consumer."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import chain, islice
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

import bind_check as old
import bind_patch
import bind_samples
from bind_ref import Outside
import flow_kit
import guard_cases as cases
import guard_patch
import host
import names_check
import verify as v


def build(root, program, args):
    folder = root / program.__module__
    folder.mkdir()
    if args.kits:
        code = flow_kit.emit(args.kits, program().encode())
        print("C", program.__module__, len(code), sha256(code).hexdigest())
        return flow_kit.build(folder, code, "bind_probe.c", args.sanitize)
    return names_check.build(folder, args.smoke, args.sanitize, program, "bind_probe.c")


def read(runners, inputs):
    docs = [(text, cases.Reference(text)) for text in inputs]
    batch = [(text, len(p.items), len(p.items)) for text, p in docs]
    _, data = old.execute(runners, batch)
    return zip(docs, old.unpack(data, len(docs)), strict=True)


def bounded(audit, text, table, full):
    n = len(table)
    peak = [] if full else None
    audit.send(text, n, n, 0, tuple(table), peak)
    if full:
        audit.flush()
        high, = peak
        assert high <= n
        audit.send(text, n, high, 0, tuple(table))
        for lim in {0, n - 1}:
            audit.send(text, lim, n, 9)
        if high:
            for room in {0, high - 1}:
                audit.send(text, n, room, 9)
        audit.flush()
        return high


def depth(audit, count, nested):
    text = cases.deep(count, nested)
    items = v.Parser(text).items
    table = [0] * len(items)
    declarations = {}
    for i, (word, _) in enumerate(items):
        if word in ("jobs", "h") or word.startswith("v"):
            table[i] = declarations.setdefault(word, i + 1)
    # Only the last v0 is out of scope.
    uses = [i for i, (word, _) in enumerate(items) if word == "v0"]
    assert len(uses) == 3 and len(declarations) == count + 2
    table[uses[-1]] = 0
    if count <= 32:
        assert table == cases.Reference(text).targets
    high = bounded(audit, text, table, True)
    print("depth" if nested else "width", count, "tokens", len(table), "peak", high)


def tables(runners, six, smoke):
    audit = old.Audit(runners)
    for text in six:
        bounded(audit, text, cases.Reference(text).targets, True)
    audit.report("after 6 status 0")
    count = 0
    for text in cases.directed():
        bounded(audit, text, cases.Reference(text).targets, True)
        count += 1
    assert count == 24
    audit.report("directed 24")
    rejected = 0
    for text in cases.excluded():
        try:
            cases.Reference(text)
        except Outside:
            n = len(v.Parser(text).items)
            audit.send(text, n, n, 24)
            rejected += 1
        else:
            raise AssertionError(text)
    assert rejected == 12
    audit.report("outside 12")
    for nested in (True, False):
        for count in (8, 128 if smoke else 4096):
            depth(audit, count, nested)
    audit.report("limits")
    for text in bind_samples.directed():
        bounded(audit, text, cases.Reference(text).targets, True)
    for text in bind_samples.generated(32 if smoke else 2000, 2401):
        bounded(audit, text, cases.Reference(text).targets, False)
    audit.report("old")
    if smoke:
        return
    total = syntax = 0
    for row, text in cases.files():
        try:
            ref = cases.Reference(text)
        except v.Error:
            assert row["compiler"] == "E_SYNTAX"
            syntax += 1
            continue
        assert ("guard" in ref.roles.values()) == (row["path"] in cases.SIX)
        bounded(audit, text, ref.targets, False)
        total += 1
    assert (total, syntax) == (118, 2)
    audit.report("files 118 parsed 2 syntax")
    for text in cases.matrix():
        bounded(audit, text, cases.Reference(text).targets, False)
    audit.report("matrix")


def consumer(root, runners, six, smoke):
    children = {}
    for mode in ("stock", "bound"):
        folder = root / mode
        host.build(folder, None)
        if mode == "bound":
            bind_patch.install(folder)
            guard_patch.consumer(folder)
        shutil.copyfile(v.HERE / "bind_child.py", folder / "child.py")
        children[mode] = folder

    def answers(mode, requests):
        data = "".join(json.dumps(q) + "\n" for q in requests).encode()
        proc = sp.run([sys.executable, "-S", "child.py", mode], cwd=children[mode],
                      env=dict(os.environ, PYTHONHASHSEED="0"), input=data,
                      capture_output=True, timeout=120)
        assert not proc.returncode and not proc.stderr, proc.stderr[-600:]
        values = [json.loads(row) for row in proc.stdout.splitlines()]
        assert len(values) == len(requests)
        return values

    # Bad declaration link, missing use in a body, missing use in the next term.
    tests = []
    for i, role in ((0, "guard"), (0, "local"), (8, "local")):
        text = list(cases.directed())[i]
        ref = cases.Reference(text)
        at, = [j for j, kind in ref.roles.items() if kind == role and ref.items[j][0] == "hit"]
        links = ref.targets.copy()
        links[at] = 0
        tests.append((text, links))
    for before, after in zip(answers("stock", tests), answers("bound", tests), strict=True):
        assert all(a[0] == "ok" and b[0] == "E_TYPE" for a, b in zip(before, after, strict=True))
    print("consumer controls", len(tests), flush=True)

    def verify(label, rows):
        counts, digest = Counter(), sha256()
        while block := list(islice(rows, 256)):
            requests = []
            for (text, ref), (status, at, got, _) in read(runners, block):
                assert status == 0 and got == tuple(ref.targets)
                requests.append((text, got))
            stock, bound = (answers(mode, requests) for mode in children)
            for (text, _), a, b in zip(requests, stock, bound, strict=True):
                assert a == b, (text[:300], a, b)
                assert len(a) == 2
                if label == "six":
                    assert a[0][0] == a[1][0] == "ok"
                counts[a[0][0]] += 1
                counts["ir_" + a[1][0]] += 1
                digest.update(json.dumps(a).encode() + b"\n")
        print(label, dict(sorted(counts.items())), digest.hexdigest(), flush=True)

    verify("six", iter(six))
    verify("consumer", chain(cases.directed(), () if smoke else cases.matrix()))


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--kits", type=Path, nargs=2)
    args = opt.parse_args()
    if args.smoke:
        six = [(v.HERE.parents[1] / path).read_text() for path in cases.SIX]
    else:
        six = [text for row, text in cases.files() if row["path"] in cases.SIX]
    assert len(six) == 6
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        before = build(root, old.program, args)
        for (_, p), (status, at, links, _) in read(before, six):
            assert status == 24 and not links and p.items[at][0] == "let"
        print("before 6 status 24", *before, flush=True)
        runners = build(root, guard_patch.program, args)
        tables(runners, six, args.smoke)
        consumer(root, runners, six, args.smoke)


if __name__ == "__main__":
    main()
