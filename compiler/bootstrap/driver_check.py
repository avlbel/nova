"""Verify the standalone B4 error channel against Nova's Python parser."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
import tempfile

import arithmetic_host
import program_check
import tree_compare
import verify as v

FLAG = "--diagnostics=json"


def invoke(exe, raw, *args):
    p = sp.run([exe, *args], input=raw, capture_output=True, timeout=30)
    assert p.returncode in (0, 2), (args, raw[:90], p.returncode, p.stderr[:300])
    if not p.returncode or FLAG not in args:
        assert not p.stderr, (raw[:90], p.stderr[:300])
    if p.returncode:
        assert not p.stdout, (raw[:90], "partial output")
    return p.returncode, p.stdout, p.stderr


def refusal(exe, raw, *args):
    status, _, error = invoke(exe, raw, FLAG, *args)
    assert status == 2
    return decode(raw, error)


def decode(raw, error):
    assert error.endswith(b"\n") and error.count(b"\n") == 1, (
        raw[:90],
        error,
    )
    assert len(error) <= 160
    d = json.loads(error)
    assert set(d) == {"code", "reason", "pos", "span"}
    assert json.dumps(d, separators=(",", ":")).encode() + b"\n" == error
    return d


def examples():
    return (
        (b"fn f(", "E_SYNTAX", "name", "EOF", [5, 5]),
        (b"fn f(a:int[4..2]){}", "E_RANGE_TYPE", "empty", "1:8", [7, 10]),
        (b"fn keep(x:&i32)->&i32{return x}", "B4_PROFILE", "signature", "1:4", [3, 7]),
        (
            b"fn f(){if let x=none {}}",
            "B4_PROFILE",
            "conditional_binding",
            "1:11",
            [10, 13],
        ),
        (b"fn f(){f()}", "B4_CYCLE", "recursive_call", "1:4", [3, 4]),
        (b"fn f()->usize{return x}", "B4_CHECK", "unknown_variable", "1:22", [21, 22]),
        (b"fn f()->usize{return false}", "B4_CHECK", "type_mismatch", "1:22", [21, 26]),
        (b"", "B4_EMIT", "no_declarations", None, None),
        (b"\xf0\x9f", "B4_INPUT", "utf8", None, None),
        (b" " * 131073, "B4_INPUT", "size", None, None),
    )


def directed(exe):
    for data, code, reason, pos, span in examples():
        assert invoke(exe, data) == (2, b"", b"")
        d = refusal(exe, data)
        assert d == dict(code=code, reason=reason, pos=pos, span=span), (data[:90], d)
    data = b"fn f(){}"
    valid = invoke(exe, data)
    assert valid[0] == 0 and valid[1]
    assert invoke(exe, data, FLAG) == valid
    exact = len(valid[1])
    assert invoke(exe, data, FLAG, str(exact)) == valid
    for limit in ("0", str(exact - 1)):
        assert refusal(exe, data, limit)["code"] == "B4_EMIT"
    for limit in ("", "x", "-1", "4194561"):
        assert refusal(exe, data, limit)["reason"] == "arguments"
    assert refusal(exe, data, "1", "2")["reason"] == "arguments"
    assert invoke(exe, data + b" " * (131072 - len(data)), FLAG) == valid
    print("directed ok", flush=True)


def messages(message):
    known = {
        "expected name": "name",
        "expected usize bound": "bound",
        "empty integer range": "empty",
        "unexpected end": "unexpected_end",
        "expected fn, struct or entity": "declaration",
        "invalid UTF-8 string literal": "string_literal",
        "chained comparison": "chained_comparison",
        "expected assignment or call": "assignment_or_call",
    }
    if message in known:
        return known[message]
    if message.startswith("duplicate "):
        return "duplicate"
    for char, key in zip(
        ":\u003c>\n,.]{(=)",
        "colon less greater newline comma dot right_bracket left_brace left_paren assign right_paren".split(),
        strict=True,
    ):
        if message.startswith(f"expected {char!r}, got "):
            return key
    raise AssertionError(message)


def verify(text, d):
    try:
        v.Parser(text).parse()
    except v.Error as err:
        assert d and (d["code"], d["pos"], d["reason"]) == (
            err.code,
            err.pos,
            messages(err.message),
        ), (text[:160], err, d)
    else:
        if not d:
            return
        assert d["code"] in (
            "B4_PROFILE",
            "B4_CHECK",
            "B4_BORROW",
            "B4_CYCLE",
            "B4_EMIT",
        ), (
            text[:160],
            d,
        )
        if d["code"] == "B4_EMIT":
            assert d["pos"] is None and d["span"] is None
            return
    for start, end, line, col, kind in v.oracle(text):
        if d["pos"] == ("EOF" if kind == 2 else f"{line}:{col}"):
            assert d["span"] == [start, end], (text[:160], d, start, end)
            return
    raise AssertionError((text[:160], d))


def inputs(count, change):
    if change is not None:
        yield from program_check.changes(change)
        return
    import emit_check
    import fixed_admission

    for _, text in v.corpus():
        yield text
    yield emit_check.program()
    yield program_check.program()
    for _, text in (*fixed_admission.matrix(), *fixed_admission.edges()):
        yield text
    yield from program_check.examples()
    yield from v.special()
    yield from program_check.fuzz(count, 2351)
    yield from tree_compare.quoted(count)
    yield from v.fuzz(count, 2633)


def compare(exe, count, change, before, *, accepted=None):
    counts, reasons = Counter(), Counter()
    digest = sha256()
    largest = 0
    for i, text in enumerate(inputs(count, change)):
        raw = text.encode()
        result = invoke(exe, raw)
        if before:
            assert invoke(before, raw) == result, (i, raw[:90])
        status, output, error = invoke(exe, raw, FLAG)
        assert result[:2] == (status, output)
        if status:
            d = decode(raw, error)
            counts[d["code"]] += 1
            reasons[d["reason"]] += 1
            largest = max(largest, len(error))
        else:
            assert output
            counts["ok"] += 1
            if accepted is not None:
                accepted(i, raw, output)
            d = None
        if len(raw) > 131072:
            assert d == dict(code="B4_INPUT", reason="size", pos=None, span=None)
        else:
            verify(text, d)
        digest.update(
            sha256(raw).digest() + sha256(output).digest() + sha256(error).digest()
        )
        if (i + 1) % 5000 == 0:
            print("checked", i + 1, flush=True)
    assert largest <= 160 and counts["E_SYNTAX"]
    if change is None:
        assert counts["ok"]
    else:
        assert sum(counts.values()) == 33884
    print("counts", sum(counts.values()), dict(sorted(counts.items())))
    print("reasons", dict(sorted(reasons.items())))
    print("largest", largest, "sha256", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--cc", choices=("gcc", "clang"), default="gcc")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--random", type=int, default=10000)
    opt.add_argument("--change", type=int, choices=range(5))
    opt.add_argument("--before", type=Path)
    opt.add_argument("--smoke", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "compiler"
        arithmetic_host.build(exe, args.cc, args.sanitize, places=True)
        directed(exe)
        if not args.smoke:
            compare(exe, args.random, args.change, args.before)
