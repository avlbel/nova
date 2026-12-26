"""Audit the standalone profile decision before C emission on two trusted kits."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

import driver_check as dc
import emit_check
import fixed_admission
import fixed_diagnostics
import headroom
import local_check
import order_check
import snapshot_ref
from subset import Compiler, Error
import verify as v

HERE = Path(__file__).resolve().parent
BASE = "34fbffd794f6ef8f43e3cbeffb75c5e32af84439"
CC = ("gcc", "clang")


def source():
    return (local_check.program() + (HERE / "native_check.nova").read_text()).encode()


def installed(root, kits):
    # Restrict the build path after the kits are available. Do not copy Python.
    tools = root / "tools"
    tools.mkdir()
    for name in (*CC, "as", "ld", "bash", "realpath", "dirname", "basename", "mktemp",
                 "cat", "cp", "ln", "rm"):
        (tools / name).symlink_to(shutil.which(name))
    env = {"PATH": str(tools), "LC_ALL": "C"}
    assert not shutil.which("python3", path=env["PATH"])
    builds = {}
    code = None
    for cc in CC:
        for seed, kit in zip(CC, kits, strict=True):
            tag = cc + "-" + seed
            exe = root / tag
            cmd = ["bash", "build_check.sh", "--cc", cc, kit, exe]
            sp.run(cmd, check=True, env=env, cwd=HERE, timeout=120)
            data = exe.read_bytes()
            assert b"libpython" not in data and b"fn_emit_module" not in data
            again = sp.run(cmd, capture_output=True, env=env, cwd=HERE, timeout=20)
            assert again.returncode == 2 and exe.read_bytes() == data
            c = sp.check_output(["bash", kit / "c11.sh", dc.FLAG], input=source(), env=env, timeout=30)
            assert code is None or c == code
            code = c
            assert b"fn_profile_steps(" in c and b"fn_emit_module(" not in c
            print("build", tag, len(data), sha256(data).hexdigest(), flush=True)
            builds[tag] = exe
        assert builds[cc + "-gcc"].read_bytes() == builds[cc + "-clang"].read_bytes()

    (root / "lexer.c").write_bytes(code)
    print("C", len(code), sha256(code).hexdigest(), flush=True)
    for cc in CC:
        exe = root / (cc + "-san")
        flags = [*v.FLAGS, *v.SAN, "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
        sp.run([cc, *flags, "-I", root, HERE / "native_check_driver.c", "-o", exe], check=True)
        data = exe.read_bytes()
        assert b"__asan_" in data and b"__ubsan_" in data
        builds[cc + "-san"] = exe
    return builds


def check(exe, raw, *args):
    p = sp.run([exe, *args], input=raw, capture_output=True, timeout=30, env={"PATH": ""})
    assert not p.stdout and p.returncode in (0, 2), (exe.name, raw[:90], p.returncode, p.stderr[:300])
    if p.returncode:
        dc.decode(raw, p.stderr)
    else:
        assert not p.stderr
    return p.returncode, p.stderr


def decision(source):
    try:
        Compiler(source).build(library=True)
    except Error as err:
        return err.code
    return "ok"


def audit(root, kits):
    directory = root / "oracle"
    fixed_diagnostics.prepare(directory)
    admission = [src.encode() for _, src in (*fixed_admission.matrix(), *fixed_admission.edges())]
    cases = [(directory / f"{i}.nova").read_bytes() for i in range(242)]
    assert len(set(admission)) == 198 and set(admission) <= set(cases)
    src = source()
    assert decision(src.decode()) == "ok"
    print("source", len(src), sha256(src).hexdigest())
    builds = installed(root, kits)
    stats, digest = Counter(), sha256()

    def compare(group, label, raw, *, expected=None, capacity=None):
        replies = [check(exe, raw) for exe in builds.values()]
        status, error = replies[0]
        assert all(r == replies[0] for r in replies), (group, label)
        if expected is not None:
            assert (status, error) == expected, (group, label, error, expected)
        args = [] if capacity is None else [str(capacity)]
        old = [dc.invoke(kit / "emit", raw, dc.FLAG, *args) for kit in kits]
        assert old[0] == old[1]
        rc, output, err = old[0]
        if rc and dc.decode(raw, err)["reason"] == "generation":
            assert status == 0, (group, label, error)
            print("generation", group, label, len(raw), capacity)
            stats["generation"] += 1
        else:
            assert (rc, err) == (status, error), (group, label, err, error)
            assert bool(output) == (rc == 0)
        code = dc.decode(raw, error)["code"] if status else "ok"
        stats[group, code] += 1
        for data in (raw, bytes([status]), error, bytes([rc]), output, err):
            digest.update(sha256(data).digest())
        return code

    for i, raw in enumerate(cases):
        expected = (directory / f"{i}.json").read_bytes()
        compare("oracle", i, raw, expected=(2 if expected else 0, expected))
    print("oracle matched", len(cases), "including", len(admission), flush=True)
    pairs = Counter()
    for name, text in snapshot_ref.files(BASE, 134):
        code = compare("repo", name, text.encode())
        py = decision(text)
        assert code != "ok" or py == "ok", (name, py)
        pairs[py, code] += 1
        print("file", name, py, code)
    for key in sorted(pairs):
        print("pair", *key, pairs[key])
    for name, raw in (("generator", emit_check.program().encode()),
                      ("parser", order_check.program().encode()), ("checker", src)):
        compare("self", name, raw, expected=(0, b""))
    good = b"fn f()->usize{return 42}"
    for n in (131071, 131072, 131073):
        code = compare("limit", n, good.ljust(n))
        assert code == ("ok" if n <= 131072 else "B4_INPUT")
    for raw in (b"\x80", b"\xe0\x80\x80", b"\xed\xa0\x80", b"\xf4\x90\x80\x80"):
        assert compare("utf8", raw.hex(), raw) == "B4_INPUT"
    for raw in (b"fn f(){missing()}\nfn g(", b"fn f(){f()}\nfn g()->usize{return false}"):
        assert compare("first", raw, raw) in ("E_SYNTAX", "B4_CYCLE")
    compare("output", "zero", good, capacity=0, expected=(0, b""))
    compare("output", "dense", headroom.repeated("1", 11), expected=(0, b""))
    for exe in builds.values():
        status, err = check(exe, good, "extra")
        assert status == 2 and dc.decode(good, err)["reason"] == "arguments"
    for key in sorted(k for k in stats if isinstance(k, tuple)):
        print("count", *key, stats[key])
    print("generation only", stats["generation"])
    print("verified", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kits", type=Path, nargs=2)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        audit(Path(work), [p.resolve() for p in args.kits])
