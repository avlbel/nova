"""Fresh-process differential checks against a pristine copy, including LLVM output."""

from argparse import ArgumentParser
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import host
import verify as v

COMMANDS = (
    "--check",
    "--inspect",
    "--inspect --partial",
    "--emit-c",
    "--emit-c --opt-ir",
    "--inspect --opt-ir --ir-digits",
    "--check --opt-ranges",
    "--backend llvm --emit-llvm",
    "--backend llvm --object -o check.o",
)


def basic():
    for _, s in v.corpus():
        yield s.encode()
    for s in (
        "",
        "fn f(){ return absent }\r\nfn g() {}",
        "fn f(\n",
        "fn f() -> i32 { return 0 }\r\n//🙂",
        'fn f() { let x = "a🙂" @ }\n',
        "fn f(x: usize) -> usize { return x }",
        'fn f(){ let x="\\u0000" }',
        "fn main() -> i32 { return 0 }",
        '"unterminated',
        "\x00fn f(){}",
        "fn f(x: i32) -> i32 { return x }\nfn g() { unknown() }",
        "fn f() { var x = Array<i32>()\nx.push(0) }\r",
    ):
        yield s.encode()
    yield from (b"\xff", b"a\r\n\xf0\x9f", b"//\xed\xa0\x80\n", b'"\xc0\x80"')


def changes():
    idx = 0
    for name, s in v.corpus():
        raw = s.encode()
        for start, end, *_ in v.oracle(s):
            if start == end:
                continue
            op = idx % 5
            if op == 0:
                data = raw[:start] + raw[end:]
            elif op == 1:
                data = raw[:start] + b'"' + raw[end:]
            elif op == 2:
                data = raw[:start] + "🙂".encode() + raw[start:]
            elif op == 3:
                data = raw[:end]
            else:
                data = raw[:start] + b"\t \r\n" + raw[start:]
            yield name, start, op, data
            idx += 1


def jobs(mutate):
    if mutate:
        for i, (name, start, op, source) in enumerate(changes()):
            # Phase shifts between editing operations, modes and diagnostics.
            yield (name, start, op), source, COMMANDS[i % 7], (i // 7) % 2
    else:
        for pos, source in enumerate(basic()):
            for mode in COMMANDS:
                for diag in (0, 1):
                    yield ("base", pos, -1), source, mode, diag


def call(script, root, mode, diag):
    cwd = root / "run"
    obj = cwd / "check.o"
    assert not obj.exists()
    cmd = [sys.executable, "-S", script, "--library", *mode.split()]
    if diag:
        cmd += ["--diagnostics", "json"]
    p = sp.run(
        [*cmd, "sample.nova"],
        cwd=cwd,
        env=dict(os.environ, PYTHONHASHSEED="0"),
        capture_output=True,
        timeout=30,
    )
    assert (
        p.returncode in (0, 1) and b"Traceback (most recent call last)" not in p.stderr
    ), (cmd, p.returncode, p.stderr[:500])
    data = b""
    if obj.exists():
        assert "--object" in mode and not p.returncode
        data = obj.read_bytes()
        assert data.startswith(b"\x7fELF")
        obj.unlink()
    assert bool(data) == ("--object" in mode and not p.returncode)
    if p.returncode:
        assert p.stderr.startswith((b"sample.nova:", b'{"source":"sample.nova"')), (
            p.stderr[:320]
        )
    else:
        assert not p.stderr, p.stderr[:320]
    return (p.returncode, p.stdout, p.stderr, data)


def digest(h, values):
    for x in values:
        data = x if isinstance(x, bytes) else str(x).encode()
        h.update(v.SIZE.pack(len(data)))
        h.update(data)


def audit(root, mutate, index, shards, first, stop, runs=None, cases=None):
    if runs is None:
        runs = [
            host.build(root / (cc or "python"), cc) for cc in (None, "gcc", "clang")
        ]
    assert len(runs) >= 2
    file = root / "run" / "sample.nova"
    file.parent.mkdir()
    status, counts = Counter(), Counter()
    inp = hashlib.sha256()
    out = hashlib.sha256()
    seen = 0
    for i, (key, data, mode, diag) in enumerate(
        jobs(mutate) if cases is None else cases
    ):
        if i < first or i % shards != index:
            continue
        if stop is not None and i >= stop:
            break
        file.write_bytes(data)
        try:
            expected = call(runs[0], root, mode, diag)
            for run in runs[1:]:
                result = call(run, root, mode, diag)
                for label, a, b in zip(
                    ("exit", "out", "err", "object"), expected, result
                ):
                    if a != b:
                        raise AssertionError(
                            (run.parent.name, label, str(a)[:250], str(b)[:250])
                        )
            assert file.read_bytes() == data
            reason = "ok"
            if expected[0]:
                if expected[2].startswith(b"{"):
                    reason = json.loads(expected[2])["code"]
                elif b"codec can't decode" in expected[2]:
                    try:
                        data.decode()
                    except UnicodeDecodeError:
                        reason = "decode"
                    else:
                        raise AssertionError(expected[2][:256])
                else:
                    assert not diag, expected[2][:256]
                    reason = "text"
            status[reason] += 1
        except Exception as exc:
            raise RuntimeError((i, key, mode, diag)) from exc
        counts[mode] += 1
        digest(inp, (i, *key, data, mode, diag))
        digest(out, expected)
        seen += 1
        if seen % 250 == 0:
            print("checked", seen, "last", i, flush=True)
    assert seen
    print(
        json.dumps(
            dict(
                cases=seen,
                status=status,
                counts=counts,
                inputs=inp.hexdigest(),
                answers=out.hexdigest(),
            ),
            sort_keys=True,
        ),
        flush=True,
    )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    p.add_argument("--mutate", action="store_true")
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--shards", type=int, default=1)
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--stop", type=int)
    args = p.parse_args()
    assert 0 <= args.index < args.shards
    with tempfile.TemporaryDirectory() as work:
        audit(Path(work), args.mutate, args.index, args.shards, args.first, args.stop)


if __name__ == "__main__":
    main()
