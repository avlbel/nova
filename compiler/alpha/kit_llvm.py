"""Parity of the optional LLVM backend on Linux x86-64, without a C driver."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile


def verify(nova, compiler, root):
    tools = root / "no cc"
    tools.mkdir()
    (tools / "python3").symlink_to(sys.executable)
    (tools / "readlink").symlink_to(shutil.which("readlink"))
    lld = os.environ.get("LLD") or shutil.which("ld.lld")
    assert lld and Path(lld).is_absolute(), "set LLD to an absolute path"
    env = dict(os.environ, PATH=str(tools), TMPDIR=str(root), LLD=lld, HOME=str(root))
    no_lib = dict(env, NOVA_LLVM_LIB=str(root / "absent.so"))
    no_lld = dict(env, LLD=str(root / "absent.ld.lld"))
    src = root / "проект 1.nova"
    out = root / "мой файл"
    commands = ([sys.executable, "-EBS", compiler / "nova01.py"], [nova])
    count = Counter()

    def run(command, settings):
        p = sp.run(command, cwd=root, env=settings, stdin=sp.DEVNULL,
                   capture_output=True, timeout=60)
        assert b"Traceback" not in p.stderr, (command, p.stderr[-500:])
        return p.returncode, p.stdout, p.stderr

    def pair(code, *flags, settings=env, error=b"", kind="text", status=0):
        src.write_text(code)
        results = []
        for cmd in commands:
            out.write_bytes(b"keep")
            proc = run([*cmd, "--backend", "llvm", *flags, src.name, "-o", out.name], settings)
            data = out.read_bytes()
            assert src.read_text() == code
            if error:
                assert proc[:2] == (1, b"") and error in proc[2] and data == b"keep", proc
            else:
                assert proc == (0, b"", b"") and data != b"keep", proc
                if kind in ("pie", "object"):
                    assert data.startswith(b"\x7fELF\x02\x01") and data[18:20] == b"\x3e\x00"
                    assert int.from_bytes(data[16:18], "little") == (3 if kind == "pie" else 1)
                if kind == "pie":
                    assert run([out], settings) == (status, b"", b"")
            results.append((proc, data))
        assert results[0] == results[1], (flags, kind, "parity mismatch")
        count["rejected" if error else kind] += 1
        return results[0]

    scalar = "fn main()->i32{return 37}\n"
    owner = ("fn main()->i32{var a=Array<usize>()\na.push(7)\n"
             "if a[0]==7{return 26}\nreturn 1}\n")
    compact = (compiler / "examples/v01/compact.nova").read_text()
    library = compact.split("fn main")[0].replace(
        "item.stock > 0", "read+1 < items.len && item.stock > items[read+1].stock")
    unavailable = dict(no_lib, LLD=no_lld["LLD"])
    _, ir = pair(owner, "--emit-llvm", settings=unavailable)
    assert b"@mmap" in ir
    _, info = pair(compact, "--inspect", settings=unavailable)
    assert json.loads(info)["compact"]["writes"] == ["items"]
    pair(scalar, kind="pie", status=37)
    pair(owner, "--stack-capacity", "1", kind="pie", status=26)
    pair(compact, kind="pie")
    pair(library, "--library", "--object", "--llvm-neighbor", kind="object", settings=no_lld)
    pair(scalar, "--object", settings=no_lib, error=b"absent.so")
    pair(scalar, settings=no_lld, error=b"absent.ld.lld")
    bad = "fn main()->i32{var a=Array<i32>()\nreturn 0}"
    proc, _ = pair(bad, "--diagnostics=json", settings=unavailable, error=b"E_LLVM_SCOPE")
    assert json.loads(proc[2])["code"] == "E_LLVM_SCOPE"
    print(json.dumps(count, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("nova", type=Path, help="installed bin/nova")
    parser.add_argument("compiler", type=Path, help="reference compiler/ directory")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions enabled")
    with tempfile.TemporaryDirectory() as work:
        verify(args.nova.absolute(), args.compiler.absolute(), Path(work))
