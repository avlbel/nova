"""Reissue the compiler and check library C and both error channels under sanitizers."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import tempfile

import counter_replay
import driver_check as dc
import fixed_diagnostics
import native_check as native
import owner_compare
import snapshot_ref


def examples():
    header = "fn f(b:bool, seed:usize)->usize{var n=seed\n"
    for i, body in enumerate((
        "if b{n=n+1}", "if b{n=(n+1)}", "if b{}else{n=n+1}", "if b{n=n+1}else{n=0}",
        "if b{n=n+1\nn=n+1}", "if b{n=seed+1}", "if b{n=n-1}", "if b{n=1+n}",
        "if b{n=n+0}", "if b{n=n+2}", "if b{n=n+seed}",
        "if b{if !b{n=n+1}}", "if b{n=n+1}\nif !b{n=n+1}",
        "if b{n=n+1}else{}", "if b{n=n+1}else{n=n+1}",
        "var a=Array<usize>()\nif b{a[0]=a[0]+1}",
    )):
        yield f"guard-{i}", header + body + "\nreturn n}", {0: 1, 1: 1, 11: 1, 12: 2, 13: 1}.get(i, 0)
    yield "signed", "fn f(b:bool,s:i32)->i32{var n=s\nif b{n=n+1}\nreturn n}", 0
    yield "record", ("struct A{n:usize}\nfn f(b:bool)->usize{var a=A{n:0}\n"
                     "if b{a.n=a.n+1}\nreturn a.n}"), 0
    for i, body in enumerate(("n=n+true", "n=ghost+1", "seed=seed+1", "n=n+1\nunknown()")):
        yield f"error-{i}", header + "if b{" + body + "}\nreturn n}", -1
    for i, (name, guard) in enumerate(product(
        ("score", "total", "alerts", "other", "x1"),
        ("b", "!b", "b && !b", "b || 4 / value > 0", "value > 0", "b && (b || !b)"),
    )):
        yield (f"rename-{i}", f"fn f(b:bool,value:usize)->usize{{var {name}=value\n"
               f"if {guard} {{ {name}={name}+1 }}\nreturn {name}}}", 1)


def audit(root, old, kits):
    oracle = root / "oracle"
    fixed_diagnostics.prepare(oracle)
    variants = list(owner_compare.build(root, kits, "counter"))
    for kit in variants:
        owner_compare.limits(kit)
        # Exercise the cap while emitting the replacement itself, too.
        raw = next(examples())[1].encode()
        exe = kit / "emit"
        valid = dc.invoke(exe, raw, dc.FLAG)
        assert not valid[0] and b"=nv_unsigned(v" in valid[1]
        size = len(valid[1])
        assert dc.invoke(exe, raw, dc.FLAG, str(size)) == valid
        for capacity in (0, size - 1, valid[1].index(b"=nv_unsigned(v") + 5):
            assert dc.refusal(exe, raw, str(capacity))["code"] == "B4_EMIT"
    prefix = (old / "prefix.h").read_bytes()
    counts, digest = Counter(), sha256()

    def compare(group, name, raw, expected=None, want=None):
        previous = dc.invoke(old / "emit", raw, dc.FLAG)
        assert native.check(old / "check", raw) == (previous[0], previous[2])
        for kit in variants:
            result = dc.invoke(kit / "emit", raw, dc.FLAG)
            assert native.check(kit / "check", raw) == (previous[0], previous[2]), (group, name)
            if kit == variants[0]:
                first = result
            else:
                assert result == first, (group, name)
        if expected is not None:
            assert previous == first and expected == (first[0], first[2]), (group, name)
        hits = counter_replay.compare(previous, first, (group, name), prefix)
        if want is not None:
            assert (hits if not first[0] else -1) == want, (name, hits, want, first[2])
            assert (native.decision(raw.decode()) == "ok") == (want >= 0)
        if hits:
            print("changed", group, name, hits)
        counts[group, "changed" if hits else "reject" if first[0] else "same"] += 1
        for data in (raw, bytes([first[0]]), previous[1], first[1], first[2]):
            digest.update(sha256(data).digest())

    for name in ("check", "generator"):
        compare("bootstrap", name, (root / "source" / (name + ".nova")).read_bytes())
    for name, src, want in examples():
        compare("direct", name, src.encode(), want=want)
    for i in range(242):
        error = (oracle / f"{i}.json").read_bytes()
        compare("oracle", i, (oracle / f"{i}.nova").read_bytes(), (2 if error else 0, error))
    for name, text in snapshot_ref.files(native.BASE, 134):
        compare("repo", name, text.encode())
    for k in sorted(counts):
        print("count", *k, counts[k])
    print("verified", counts.total(), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("old", type=Path)
    opt.add_argument("kits", type=Path, nargs=2)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        audit(Path(work), args.old.resolve(), [p.resolve() for p in args.kits])
