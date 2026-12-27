"""Audit --extended-fields against the measured record profile and the Python CLI."""

from argparse import ArgumentParser
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import emit_host
import host
import install_check
import member_install
import record_examples
import record_fields
import result_cli
import snapshot_cli
import snapshot_install

FLAG = "--extended-fields"


def conflicts(root):
    flags = (*snapshot_install.FLAGS, "snapshots", "members")
    for flag in flags:
        folder = root / flag
        cmd = [sys.executable, "-S", emit_host.__file__, folder, "--" + flag, FLAG]
        p = sp.run(cmd, capture_output=True, timeout=30)
        assert p.returncode == 2 and FLAG.encode() in p.stderr and not folder.exists(), flag
        try:
            emit_host.build(folder, extended_fields=True, **{flag: True})
        except ValueError:
            assert not folder.exists()
        else:
            raise AssertionError(flag)
    existing = root / "existing"
    existing.mkdir()
    marker = existing / "keep"
    marker.write_bytes(b"untouched")
    try:
        emit_host.build(existing, extended_fields=True)
    except FileExistsError:
        assert list(existing.iterdir()) == [marker] and marker.read_bytes() == b"untouched"
    else:
        raise AssertionError("existing folder")
    print("conflicts CLI and API", len(flags), "existing preserved", flush=True)


def controls():
    pair = record_fields.PAIR
    for i, text in enumerate(record_examples.shapes(2)):
        yield f"shape{i}.nova", text, "ok"
    for i, (src, code) in enumerate((
        ("let b=B{n:true}\nif b.n{return 2}\nreturn 1", "ok"),
        ("let b=B{n:true}\nreturn b.n", "E_TYPE"),
        ("let x=a[0]\nlet y=x\ny.n=1\nreturn 0", "E_MUT"),
        ("let x=a[0]\nvar y=x\ny.n=2\nreturn y.n", "ok"),
        ("ghost()\nlet p=A{n:true}\nreturn p.n", "E_UNKNOWN"),
        ("let p=A{n:1}\nlet q=p\nreturn q.n", "ok"),
    )):
        yield f"case{i}.nova", pair + "fn f(a:&Array<A>)->i32{\n" + src + "\n}", code


def check(root, exact):
    conflicts(root)
    expected = install_check.read("record-cost")["builds"]
    folders = {}
    for key in snapshot_cli.KEYS:
        folder = folders[key] = root / key
        if key == "python":
            host.build(folder, None)
        else:
            variant, cc = key.split("-")
            flag = "--members" if variant == "old" else FLAG
            cmd = [sys.executable, "-S", emit_host.__file__, folder, "--cc", cc, flag]
            sp.run(cmd, check=True, stdout=sp.PIPE, timeout=180)
            p = sp.run(cmd, capture_output=True, timeout=30)
            assert p.returncode and b"FileExistsError" in p.stderr
        same = install_check.verify(folder, expected[key])
        print(key, len(expected[key]), "all" if same else "except emit", flush=True)
        if exact:
            assert same, key
        p = sp.run([sys.executable, "-S", folder / "nova01.py", FLAG, "--check", "a.nova"],
                   capture_output=True, timeout=30)
        assert p.returncode == 2 and FLAG.encode() in p.stderr and not p.stdout
    member_install.check_ir(folders)
    snapshot_install.requests(root, folders, base=result_cli.BASE, extra=list(controls()),
                              counts={"ok": 79, "E_TYPE": 37, "E_UNKNOWN": 11, "E_SYNTAX": 2})


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--exact", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.exact)
