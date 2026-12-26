"""Rebuild both kits and check discarded calls against Python and existing diagnostics."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import subprocess as sp
import tempfile

import discard_exec
import driver_check as dc
import fixed_diagnostics
import native_check as native
import snapshot_ref


def builds(root, kits):
    result = []
    for cc in native.CC:
        pair = []
        for seed, kit in zip(native.CC, kits, strict=True):
            dest = root / (cc + "-" + seed)
            cmd = ["bash", "build_discard.sh", "--cc", cc, kit, dest]
            sp.run(cmd, check=True, cwd=native.HERE, timeout=180)
            data = (dest / "SHA256SUMS").read_bytes()
            assert sp.run(cmd, cwd=native.HERE, capture_output=True, timeout=30).returncode == 2
            assert data == (dest / "SHA256SUMS").read_bytes()
            sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=dest, check=True)
            pair.append(dest)
            print("kit", dest.name, sha256(data).hexdigest(), flush=True)
        for file in ("emit", "check", "SHA256SUMS", "prefix.h", "c11.sh"):
            assert (pair[0] / file).read_bytes() == (pair[1] / file).read_bytes()
        result.append(pair[0])
    return result


def examples():
    yield "minimal", "fn f()->usize{return 1}\nfn g(){f()}"
    yield "effect", discard_exec.EFFECT
    yield "order", discard_exec.ORDER
    for name, body in (
        ("earlier", "unknown()\nf(1)"),
        ("later", "f(1)\nunknown()"),
        ("twice", "f(1)\nf(2)"),
        ("wrong_return", "return f(1)"),
        ("void_arg", "f(nothing())"),
        ("method", "s.byte(0)"),
        ("cycle", "f(1)\ng(s)"),
        ("shadow", "let f=1\nf(1)"),
        ("missing_arg", "f()"),
        ("bad_arg", "f(false)"),
        ("double", "f(1)()"),
        ("wrong_use", "let x:bool=f(1)"),
        ("nothing", "nothing()"),
    ):
        yield name, "fn nothing(){}\nfn f(a:usize)->usize{return a}\nfn g(s:String){" + body + "}"
    yield "push", "fn g(a:&mut Array<usize>){a.push(3)}"
    yield "push_bad", "fn g(a:&mut Array<usize>){a.push(false)}"
    yield "overlap", ("fn h(a:&mut Array<usize>,b:&Array<usize>)->usize{return b.len}\n"
                      "fn g(a:&mut Array<usize>){h(&mut a,&a)}")
    yield "flow", "fn f()->usize{return 4}\nfn g()->usize{f()}"
    for i, (ret, value, position, reverse) in enumerate(product(
        (("usize", "a"), ("i32", "-1"), ("bool", "true"), ("String", '"ok"'), ("R", "R{n:a}")),
        ("1", "false", "absent", "f(2)"), ("f({})", "let z=f({})", "if false{{f({})}}"),
        (False, True),
    )):
        typ, expr = ret
        fun = f"fn f(a:usize)->{typ}{{return {expr}}}\n"
        caller = "fn g(){" + position.format(value) + "}\n"
        yield "matrix-" + str(i), "struct R{n:usize}\n" + (caller + fun if reverse else fun + caller)


def audit(root, kits):
    oracle = root / "oracle"
    fixed_diagnostics.prepare(oracle)
    builds_new = builds(root, kits)
    original = root / "original"
    sp.run(["bash", "build_check.sh", kits[0], original], cwd=native.HERE, check=True, timeout=120)
    digest, pairs = sha256(), Counter()

    def compare(group, label, raw, expected=None):
        old = dc.invoke(kits[0] / "emit", raw, dc.FLAG)
        assert native.check(original, raw) == (old[0], old[2])
        for kit in builds_new:
            result = dc.invoke(kit / "emit", raw, dc.FLAG)
            assert native.check(kit / "check", raw) == (result[0], result[2])
            if kit == builds_new[0]:
                first = result
            else:
                assert result == first
        a, b = old[0], result[0]
        if expected is not None:
            assert old == result and (b, result[2]) == expected
        elif a == 0:
            assert old == result, (group, label, "changed previous C")
        py = native.decision(raw.decode()) if expected is None else "-"
        if b == 0 and expected is None:
            assert py == "ok", (group, label, py)
        if old != result:
            d = dc.decode(raw, old[2])
            assert (d["code"], d["reason"]) == ("B4_CHECK", "type_mismatch"), (group, label, d)
            after = dc.decode(raw, result[2])["reason"] if b else "ok"
            print("changed", group, label, py, after, flush=True)
            if not b:
                unit = (builds_new[0] / "prefix.h").read_bytes() + result[1]
                for cc in native.CC:
                    sp.run([cc, "-std=c11", "-pedantic-errors", "-fsyntax-only", "-x", "c", "-"],
                           input=unit, timeout=30, check=True)
        pairs[group, a, b] += 1
        for data in (raw, bytes([a, b]), *old[1:], *result[1:]):
            digest.update(sha256(data).digest())
        return a, b

    for i in range(242):
        error = (oracle / f"{i}.json").read_bytes()
        compare("oracle", i, (oracle / f"{i}.nova").read_bytes(), (2 if error else 0, error))
    for name, text in snapshot_ref.files(native.BASE, 134):
        outcome = compare("repo", name, text.encode())
        if name == "compiler/versus_c/llvm01/probe.nova":
            assert outcome == (2, 0)
    for name, text in examples():
        outcome = compare("direct", name, text.encode())
        if name in ("minimal", "effect", "order", "twice"):
            assert outcome == (2, 0)
        if name in ("bad_arg", "missing_arg", "overlap", "push_bad", "wrong_use", "later", "flow"):
            assert outcome == (2, 2)
    for key in sorted(pairs):
        print("count", *key, pairs[key])
    print("verified", pairs.total(), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kits", type=Path, nargs=2)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        audit(Path(work), [p.resolve() for p in args.kits])
