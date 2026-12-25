"""Test the existing member consumer using parameter facts supplied by the Python AST."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import copy_fields
import host
import member_coverage
import member_host
import member_patch
import order_check
import snapshot_fields
import snapshot_ref
from syntax01 import Error

HERE = Path(__file__).resolve().parent
CHILD = (HERE / "param_preview_child.py").read_text()


def prepare(source):
    try:
        ref = snapshot_fields.Reference(source)
    except Error as e:
        assert e.code == "E_SYNTAX"
        return [], []
    headers, fields, params = [], {}, {}
    for at, lo, hi, _, body, _ in ref.tree.heads:
        name = ref.items[at][0]
        spans = ref.tree.spans[lo:hi]
        if body:
            signature = ref.tree.functions[name][1]
            for i, _, _ in spans:
                t = signature[ref.items[i][0]]
                params[i + 1] = t[5:] if t.startswith("&mut ") else t.removeprefix("&")
        elif name not in ref.tree.entities:
            headers.append((name, spans))
            fields[name] = {ref.items[i][0]: i + 1 for i, _, _ in spans}

    pairs = []
    for receiver, word in ref.reads:
        owner = params.get(ref.targets[receiver])
        target = fields.get(owner, {}).get(word)
        if target:
            dot = receiver + 1
            while ref.items[dot][0] == ")":
                dot += 1
            assert ref.items[dot][0] == "." and ref.items[dot + 1][0] == word
            assert not ref.targets[dot + 1]
            pairs.append((dot + 1, target))
    return headers, pairs


def cases():
    decls = "struct A { n:i32 }\nstruct B { n:bool }\n"
    yield "ok", decls + "fn f(a:A,b:&B)->i32{if b.n{return ((a)).n}\nreturn 0}"
    for typ, body, code in (
        ("A", "return a.n", "ok"),
        ("&A", "return a.n", "ok"),
        ("&mut A", "a.n=a.n+1\nreturn a.n", "ok"),
        ("&A", "a.n=1\nreturn a.n", "E_MUT"),
        ("&A", "ghost()\nreturn a.n", "E_UNKNOWN"),
        ("A", "return a.bad", "E_TYPE"),
        ("A", "let a=1\nreturn a.n", "E_TYPE"),
        ("A", "let z=a\nreturn z.n", "ok"),
        ("&Array<A>", "return a[0].n", "ok"),
    ):
        yield code, decls + f"fn f(a:{typ})->i32{{{body}}}"


def run(root, sanitize, *, native=False):
    builder = member_host
    if native:
        import param_host as builder
    controls = list(cases())
    texts = [s for _, s in controls]
    texts.extend(text for _, text in snapshot_ref.files(copy_fields.BASE, 125))
    texts.append(member_patch.ordered(order_check.program()))
    check = {0: "pair", 5: "earlier"}
    inputs = [(s, *prepare(s), check.get(i)) for i, s in enumerate(texts)]
    assert [len(row[2]) for row in inputs[:len(controls)]] == [2, 1, 1, 3, 2, 1, 0, 1, 0, 0]
    raw = "".join(json.dumps(s) + "\n" for s in texts).encode()
    prepared = "".join(json.dumps(r) + "\n" for r in inputs).encode()
    stock = member_coverage.execute(HERE.parent, raw)
    previous = None
    for cc in ("gcc", "clang"):
        folder = root / cc
        builder.build(folder, cc, sanitize)
        env = dict(os.environ, PYTHONHASHSEED="0")
        if sanitize:
            env.update(host.instrument(cc))
            env["PYTHONHASHSEED"] = "0"
            lib, = folder.glob("_nova_parse*.so")
            code = lib.read_bytes()
            assert b"__asan_" in code and b"__ubsan_" in code
        assert member_coverage.execute(folder, raw, env=env) == stock
        cmd = [sys.executable, "-S", "-c", CHILD] + (["native"] if native else [])
        p = sp.run(cmd, cwd=folder, input=prepared,
                   env=env, capture_output=True, timeout=180)
        assert not p.returncode and not p.stderr, (cc, p.stderr[-700:])
        assert previous is None or previous == p.stdout
        previous = p.stdout
    rows = [json.loads(row) for row in previous.splitlines()]
    stats = {k: Counter() for k in ("controls", "files", "ordered")}
    for i, ((expected, _), (reply, used), (_, _, pairs, _)) in enumerate(
            zip(stock, rows, inputs, strict=True)):
        assert expected == reply, (i, expected, reply)
        key = "files"
        if i < len(controls):
            assert reply[0] == controls[i][0], (i, reply)
            key = "controls"
        elif i == len(rows) - 1:
            key = "ordered"
        counts = stats[key]
        counts[reply[0]] += 1
        counts["prepared"] += len(pairs)
        if reply[0] == "ok":
            counts["available"] += len(pairs)
            counts["used"] += len(used)
    for k, counts in stats.items():
        print(k, dict(sorted(counts.items())))
    print("errors missing swap", sha256(previous).hexdigest())
    assert stats["controls"]["used"] == 7
    assert stats["files"]["used"] == 162
    assert stats["ordered"]["used"] == 47


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--native", action="store_true", help="require actual B4 targets")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), args.sanitize, native=args.native)
