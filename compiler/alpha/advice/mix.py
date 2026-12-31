"""A10. Intact A4 and intact advice from two differently built installations."""
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from samples import LAB, check
from verify import run, ENV
from verify_stream import refusal


def mix(one, other, work):
    kit = work / "kit"
    shutil.copytree(one, kit)
    lib = kit / "lib"
    sample = (LAB / "wc.nova").read_bytes()
    cli = kit / "bin/nova-suggest"
    assert not run([cli, "-"], input=sample)
    assert (lib / "SHA256SUMS").read_bytes() != (other / "lib/SHA256SUMS").read_bytes()
    for name in ("SHA256SUMS", "emit", "check", "prefix.h", "stream01.h"):
        shutil.copyfile(other / "lib" / name, lib / name)
    assert not check(lib / "suggest", sample)
    assert not run([kit / "bin/nova-stream", "--check", "-"], input=sample)
    err = refusal([cli, "-"], ENV, data=sample)
    assert err and b'"suggest":' not in err
    for name in ("suggest", "SUGGEST.sha256"):
        shutil.copyfile(other / "lib" / name, lib / name)
    assert not run([cli, "-"], input=sample)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("python3 -BS mix.py GCC_KIT CLANG_KIT")
    a, b = [Path(p).absolute() for p in sys.argv[1:]]
    for one, other in ((a, b), (b, a)):
        with TemporaryDirectory() as tmp:
            mix(one, other, Path(tmp))
    print("ok 2")
