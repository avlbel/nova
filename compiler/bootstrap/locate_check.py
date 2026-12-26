"""Check statement locations against a distinct parser and hand-marked cases."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

import driver_check as dc
from fixed_diagnostics import location, prepare
import locate_examples as examples
from native_check import BASE, CC, HERE, check, decision
import snapshot_ref
import verify as v


def positions(body):
    for node in body:
        yield node.pos
        if node.op in {"while", "loop", "if"}:
            for branch in node.args[1:]:
                yield from positions(branch)


def verify_change(raw, old, new):
    src = raw.decode()
    previous = dc.decode(raw, old)
    result = dc.decode(raw, new)
    assert previous["code"] == result["code"] == "B4_PROFILE"
    assert previous["reason"] == "body"
    assert result["reason"] in ("statement_shape", "statement_check")
    assert previous["span"] == location(src, previous["pos"])
    assert result["span"] == location(src, result["pos"])
    i, j = previous["span"]
    name = raw[i:j].decode()
    program = v.Parser(src).parse()
    body = program.functions[name][3]
    assert result["pos"] in set(positions(body)), (name, result)
    gap = int(result["pos"].split(":")[0]) - int(previous["pos"].split(":")[0])
    assert gap >= 0
    return name, previous["pos"], result["pos"], result["reason"], gap


def marked(exe):
    for key, text in examples.DIRECT.items():
        src = text.replace("@", "")
        raw = src.encode()
        rc, err = check(exe, raw)
        assert rc == 2
        d = dc.decode(raw, err)
        assert d["code"] == "B4_PROFILE"
        reason = "statement_check" if key in {"method", "call", "write", "two_functions",
                                                "after_record"} else "statement_shape"
        assert d["reason"] == reason, (key, d)
        assert d["span"] == location(src, d["pos"])
        assert d["span"][0] == len(text.split("@")[0].encode()), (key, d)
    for name, src in examples.UNCHANGED.items():
        rc, err = check(exe, src.encode())
        assert rc == (0 if name == "good" else 2)
        assert b"statement_" not in err


def builds(root, kits):
    work = root / "source"
    work.mkdir()
    sp.run(["bash", "-ec", 'source ./locate_sources.sh; locate_sources "$1"', "build", work],
           check=True, cwd=HERE, timeout=30)
    raw = (work / "locate.nova").read_bytes()
    assert decision(raw.decode()) == "ok"
    print("source", len(raw), sha256(raw).hexdigest())
    for item in ("native_check_driver.c", "bridge.c", "probe_arrays.h"):
        shutil.copyfile(HERE / item, work / item)
    generated = [sp.check_output(["bash", kit / "c11.sh", dc.FLAG], input=raw, timeout=30)
                 for kit in kits]
    assert generated[0] == generated[1]
    (work / "lexer.c").write_bytes(generated[0])
    print("C", len(generated[0]), sha256(generated[0]).hexdigest())
    result = []
    for cc, kit in zip(CC, kits, strict=True):
        exe = root / cc
        cmd = ["bash", "build_locate.sh", "--cc", cc, kit, exe]
        sp.run(cmd, cwd=HERE, check=True, timeout=180)
        data = exe.read_bytes()
        assert sp.run(cmd, cwd=HERE, capture_output=True, timeout=10).returncode == 2
        assert exe.read_bytes() == data
        flags = [cc, *v.FLAGS, *v.SAN, "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
        san = root / (cc + "-san")
        sp.run([*flags, "native_check_driver.c", "-o", san], cwd=work, timeout=180, check=True)
        data = san.read_bytes()
        assert b"__asan_" in data and b"__ubsan_" in data
        result.extend((exe, san))
    return result


def audit(root, original, kits):
    oracle = root / "oracle"
    prepare(oracle)
    exes = builds(root, kits)
    for exe in exes:
        marked(exe)
    counts, digest = Counter(), sha256()

    def compare(group, name, raw, expected=None):
        old = check(original, raw)
        if expected is not None:
            assert old == expected
        new = [check(exe, raw) for exe in exes]
        assert all(x == new[0] for x in new)
        rc, err = new[0]
        assert rc == old[0]
        if err != old[1]:
            details = verify_change(raw, old[1], err)
            print("change", group, name, *details)
            counts[group, details[3]] += 1
        else:
            counts[group, "same"] += 1
        for data in (raw, bytes([rc]), old[1], err):
            digest.update(sha256(data).digest())
        return err != old[1]

    for i in range(242):
        err = (oracle / f"{i}.json").read_bytes()
        compare("oracle", i, (oracle / f"{i}.nova").read_bytes(), (2 if err else 0, err))
    for k, text in examples.DIRECT.items():
        assert compare("marked", k, text.replace("@", "").encode())
    for k, text in examples.UNCHANGED.items():
        assert not compare("stable", k, text.encode())
    for name, src in snapshot_ref.files(BASE, 134):
        compare("valid" if decision(src) == "ok" else "invalid", name, src.encode())
    assert counts["valid", "same"] == 56
    assert counts["valid", "statement_shape"] + counts["valid", "statement_check"] == 23
    for key in sorted(counts):
        print("count", *key, counts[key])
    print("checked", counts.total(), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--examples", action="store_true")
    opt.add_argument("executable", type=Path)
    opt.add_argument("kits", type=Path, nargs="*")
    args = opt.parse_args()
    if args.examples:
        marked(args.executable.resolve())
    else:
        assert len(args.kits) == 2
        with tempfile.TemporaryDirectory() as temp:
            audit(Path(temp), args.executable.resolve(), [p.resolve() for p in args.kits])
