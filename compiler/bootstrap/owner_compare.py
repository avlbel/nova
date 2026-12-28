"""Cross-build the opt-in owner compiler and check its admission boundary."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

import driver_check as dc
import fixed_diagnostics
import native_check as native
from native_check import CC, HERE
import owner_exec
import snapshot_ref
import verify as v


def build(root, kits, profile="owner"):
    assert profile in ("owner", "counter", "reset_count")
    tools = root / "tools"
    tools.mkdir()
    for name in (*CC, "as", "ld", "bash", "realpath", "dirname", "basename", "mktemp",
                 "cat", "cp", "mv", "mkdir", "sha256sum", "cmp", "awk", "rm"):
        (tools / name).symlink_to(shutil.which(name))
    env = {"PATH": str(tools), "LC_ALL": "C"}
    assert not shutil.which("python3", path=env["PATH"])
    for cc in CC:
        first = None
        for seed, kit in zip(CC, kits, strict=True):
            dest = root / (cc + "-" + seed)
            cmd = ["bash", f"build_{profile}.sh", "--cc", cc, kit, dest]
            sp.run(cmd, check=True, env=env, cwd=HERE, timeout=240)
            data = (dest / "SHA256SUMS").read_bytes()
            assert sp.run(cmd, cwd=HERE, env=env, capture_output=True, timeout=30).returncode == 2
            assert data == (dest / "SHA256SUMS").read_bytes()
            sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=dest, check=True)
            assert first is None or first == data
            first = data
            print("kit", dest.name, sha256(data).hexdigest(), flush=True)
        yield dest
    source = root / "source"
    source.mkdir()
    collect = f'source ./{profile}_sources.sh; {profile}_sources "$1"'
    sp.run(["bash", "-ec", collect, "collect", source],
           env=env, cwd=HERE, check=True)
    for cc in CC:
        (root / (cc + "-san")).mkdir()
    for exe, module, driver in (("check", "check", "native_check_driver.c"),
                                ("emit", "generator", "emit_driver.c")):
        raw = (source / (module + ".nova")).read_bytes()
        assert len(raw) <= 131072
        # Instrument the stabilized generator, including self-applied increments.
        compiler = root / "gcc-gcc" if profile in ("counter", "reset_count") else kits[0]
        code = sp.check_output(["bash", compiler / "c11.sh", dc.FLAG], input=raw, env=env, timeout=30)
        (source / "lexer.c").write_bytes(code)
        print(module, len(raw), sha256(raw).hexdigest(), len(code), sha256(code).hexdigest(), flush=True)
        for cc in CC:
            app = root / (cc + "-san") / exe
            opts = [cc, *v.FLAGS, *v.SAN, "-no-pie", "-I", source]
            if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
                opts += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
            if exe == "emit":
                opts += ["-DEMIT_MODE=13", "-DEMIT_RECORDS=1"]
            sp.run([*opts, HERE / driver, "-o", app], check=True, timeout=240)
            owner_exec.marked(app)
    for cc in CC:
        yield root / (cc + "-san")


def examples():
    good, move, loan, _ = owner_exec.contract()
    yield "contract", good, True
    yield "move", move, False
    yield "borrow", loan, False
    yield "scopes", owner_exec.SCOPES, True
    yield "writes", owner_exec.EFFECT, True
    start = "var a=Array<usize>()\n"
    yield "empty", "fn f(){" + start + "}", True
    yield "two", "fn f(){" + start + "var b=Array<usize>()}", False
    yield "outside", "fn f(){if true{" + start + "} a.push(2)}", False
    yield "branch", "fn f(){if true{" + start + "}else{a.push(2)}}", False
    yield "return", "fn f()->usize{" + start + "return a}", False
    yield "loop", "fn f(){loop{" + start + "if a.len==0{break}}}", True
    yield "nested", "fn f(){if true{" + start + "}else{var b=Array<usize>()}}", False
    for i, init in enumerate(("let a=Array<usize>()", "var a:Array<usize> = Array<usize>()",
                              "var a=Array<bool>()", "var a=Array<i32>()", "var a=Array<usize>(1)",
                              "var a=Array<Array<usize>>()", "var a=Table<usize>()",
                              "var a=Array<usize>()\nlet x=&mut a")):
        yield f"init-{i}", "fn f(){" + init + "}", False
    helper = """fn read(a:&Array<usize>)->usize{return a.len}
fn mutate(a:&mut Array<usize>)->usize{return a.len}
fn take(a:&mut Array<usize>,v:usize){}
"""
    for i, body in enumerate(("a[0]=1", "a[0]=a[1]", "a[0]=mutate(&mut a)", "a.push(1)",
                              "read(&a)", "mutate(&mut a)", "a.push(read(&a))", "a.push(a.len)",
                              "a.push(a[0])", "a.push(1)\nlet n:usize=a[0]", "take(&mut a,2)")):
        yield f"use-{i}", helper + "fn f(){" + start + body + "}", True
    for i, body in enumerate(("a.len=1", "let b=a", "a=a", "a.push(true)", "read(a)", "read(&mut a)",
                              "mutate(a)", "mutate(&a)", "a.push(mutate(&mut a))", "let a=1",
                              "if true{var a:usize=0}", "a.push(1)\nlet n:i32=a[0]", "a.push(a)",
                              "let b=&a", "let b:usize=a", "a.push(mutate(&mut a)+read(&a))",
                              "take(&mut a,a.len)", "take(&mut a,read(&a))", "take(&mut a,mutate(&mut a))")):
        yield f"reject-{i}", helper + "fn f(){" + start + body + "}", False
    for i, (arg, value, prefix) in enumerate(product(
        ("a", "&a", "&mut a"), ("a.len", "a[0]", "read(&a)", "mutate(&mut a)", "1", "true"),
        ("", "if false{", "loop{break\n"),
    )):
        stmt = f"take({arg},{value})"
        src = helper + "fn f(){" + start + prefix + stmt + ("}" if prefix else "") + "}"
        yield f"matrix-{i}", src, None


def limits(kit):
    raw = owner_exec.contract()[0].encode()
    exe = kit / "emit"
    result = dc.invoke(exe, raw, dc.FLAG)
    assert result[0] == 0
    size = len(result[1])
    assert dc.invoke(exe, raw, dc.FLAG, str(size)) == result
    for n in (0, size-1):
        err = dc.refusal(exe, raw, str(n))
        assert (err["code"], err["reason"]) == ("B4_EMIT", "generation")
    for n in (131072, 131073):
        padded = raw.ljust(n)
        answer = dc.invoke(exe, padded, dc.FLAG)
        assert native.check(kit / "check", padded) == (answer[0], answer[2])
        if n == 131072:
            assert answer == result
        else:
            assert dc.decode(padded, answer[2])["code"] == "B4_INPUT"
    print("limits", kit.name, size, flush=True)


def audit(root, old, kits):
    oracle = root / "oracle"
    fixed_diagnostics.prepare(oracle)
    variants = list(build(root, kits))
    for kit in variants:
        limits(kit)
    digest, pairs = sha256(), Counter()

    def compare(group, label, raw, expected=None):
        previous = dc.invoke(old / "emit", raw, dc.FLAG)
        assert native.check(old / "check", raw) == (previous[0], previous[2])
        first = None
        for kit in variants:
            result = dc.invoke(kit / "emit", raw, dc.FLAG)
            assert native.check(kit / "check", raw) == (result[0], result[2])
            assert first is None or result == first
            first = result
        a, b = previous[0], result[0]
        if expected is not None:
            assert (a, previous[2]) == expected and previous == result, (group, label)
        if previous != result:
            assert a == 2, (label, "previous C changed")
            d = dc.decode(raw, previous[2])
            assert (d["code"], d["reason"]) == ("B4_PROFILE", "body"), (group, label, d)
            py = native.decision(raw.decode())
            after = dc.decode(raw, result[2])["reason"] if b else "ok"
            print("changed", group, label, py, after, flush=True)
            if not b:
                assert py == "ok", (group, label, raw, py)
                unit = (variants[0] / "prefix.h").read_bytes() + result[1]
                for cc in CC:
                    sp.run([cc, "-std=c11", "-pedantic-errors", "-fsyntax-only", "-x", "c", "-"],
                           input=unit, timeout=30, check=True)
        pairs[group, a, b] += 1
        for data in (raw, bytes([a, b]), *previous[1:], *result[1:]):
            digest.update(sha256(data).digest())
        return a, b

    for name, text, valid in examples():
        outcome = compare("direct", name, text.encode())
        if valid is not None:
            assert outcome == (2, 0 if valid else 2), (name, outcome)
    for i in range(242):
        error = (oracle / f"{i}.json").read_bytes()
        compare("oracle", i, (oracle / f"{i}.nova").read_bytes(), (2 if error else 0, error))
    for name, text in snapshot_ref.files(native.BASE, 134):
        compare("repo", name, text.encode())
    for key in sorted(pairs):
        print("count", *key, pairs[key])
    print("verified", pairs.total(), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("old", type=Path)
    opt.add_argument("kits", type=Path, nargs=2)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        audit(Path(work), args.old.resolve(), [p.resolve() for p in args.kits])
