"""Audit the A15 signature subset independently of the A14 comparison tool."""
from collections import Counter
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from exercise import ROOT, LAB, digest, run, source
from matrix import cases


def checked(kit, src):
    def call(*args):
        return sp.run(args, input=src, capture_output=True, timeout=30)
    a = call(kit/"check")
    b = call(kit/"emit", "--diagnostics=json")
    assert a.returncode == b.returncode and not a.stdout
    if a.returncode:
        assert a.returncode == 2 and a.stderr == b.stderr and not b.stdout
        error = json.loads(a.stderr)
        return error, b""
    assert not a.stderr and not b.stderr and b.stdout
    return None, (kit/"prefix.h").read_bytes() + b.stdout


def limit(kit, src):
    payload = run([kit/"emit", "--diagnostics=json"], input=src)
    n = len(payload)
    for cap in (0, n-1, n, n+1):
        p = sp.run([kit/"emit", "--diagnostics=json", str(cap)], capture_output=True,
                   input=src, timeout=30)
        if cap < n:
            assert p.returncode == 2 and not p.stdout and json.loads(p.stderr)["code"] == "B4_EMIT"
        else:
            assert not p.returncode and not p.stderr and p.stdout == payload
    return n


def expanded():
    for label, src, mode in cases():
        yield label, src.encode(), mode
    yield "example", source(ROOT), "allow"
    direct = source(ROOT).replace(b"    let left = s.left\n    let right = s.right\n", b"")
    for field in (b"left", b"right"):
        direct = direct.replace(field+b".", b"s."+field+b".")
        direct = direct.replace(b"line("+field+b",", b"line(s."+field+b",")
    yield "two-projections", direct, "reject"
    yield "original", source(LAB/"example"), "allow"


def audit(cli, owner, kits, tmp):
    entries = list(expanded())
    assert len(entries) == len(set(x[0] for x in entries)) == len(set(x[1] for x in entries)) == 75
    for label, src, mode in entries:
        target = tmp/"unit.nova"
        target.write_bytes(src)
        p = sp.run([cli, "--library", "--check", "--diagnostics=json", target],
                   capture_output=True, timeout=30)
        assert not p.stdout and p.returncode in (0, 1)
        ordinary = json.loads(p.stderr)["code"] if p.returncode else "ok"
        before, plain = checked(owner, src)
        error, code = checked(kits[0], src)
        assert (error, code) == checked(kits[1], src), label
        if mode == "allow":
            assert ordinary == "ok" and not error and code, label
            for cc in ("gcc", "clang"):
                assert not run([cc, "-std=c11", "-pedantic-errors", "-x", "c", "-",
                                "-fsyntax-only"], input=code)
        else:
            assert error and not code, label
            assert (error["reason"] == "signature") == (mode == "signature"), label
        if label == "original" or label.startswith("flat-"):
            assert before is None and plain == code, label
        else:
            assert before and before["reason"] == "signature", (label, before)
        row = dict(name=label, src=digest(src), target=mode, a3=ordinary, error=error,
                   previous=before, code=digest(code) if code else None)
        if label == "example":
            row["limit"] = [limit(k, src) for k in kits]
            assert len(set(row["limit"])) == 1
        print(json.dumps(row, sort_keys=True), flush=True)


def report():
    rows = [json.loads(v) for v in (ROOT / "audit.jsonl").read_text().splitlines()]
    for (name, src, mode), r in zip(expanded(), rows, strict=True):
        assert r["name"] == name and r["src"] == digest(src) and r["target"] == mode
        assert (not r["error"]) == bool(r["code"]) == (mode == "allow")
        assert not r["code"] or r["a3"] == "ok"
    print("libraries", len(rows), "a3", sum(x["a3"] == "ok" for x in rows),
          "owner", sum(not x["previous"] for x in rows),
          "candidate", sum(not x["error"] for x in rows))
    for k in ("allow", "signature", "reject"):
        g = [r for r in rows if r["target"] == k]
        print(k, len(g), "valid_a3", sum(r["a3"] == "ok" for r in g),
              sorted(Counter(x["error"]["reason"] if x["error"] else "ok" for x in g).items()))
    print("limit", next(r["limit"] for r in rows if r["name"] == "example"))


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (1, 5):
        raise SystemExit("python3 -BS audit.py [NOVA OWNER A15_GCC A15_CLANG]")
    if len(sys.argv) > 1:
        cli, owner, *kits = (Path(p).absolute() for p in sys.argv[1:])
        with TemporaryDirectory() as work:
            audit(cli, owner, kits, Path(work))
    else:
        report()
