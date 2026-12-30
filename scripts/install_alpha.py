"""Install the experimental Nova CLI into a new, movable directory on Linux."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile


COMPILER = Path(__file__).resolve().parents[1] / "compiler"
# Keep the set independent of local experiments and untracked files.
MODULES = """
arraymath01 arrays01 batches01 compact01 compiler01 demand01 diagnostics01
digits01 effects01 flow01 frame01 fusion01 intervals01 ir01 lanes01 llvm_native
lookup01 loopcode01 loopir01 memory01 nova01 partial01 projection01 propagate01
ranges01 recordfusion01 reduction01 scan01 selection01 store_layout01 stream01
syntax01 writer01
""".split()
LLVM = "__init__ adjacent backend borrow driver external loops owner records scalar write".split()
HEADERS = "runtime01 scan01 stream01 strings01 writer01".split()
EXAMPLES = "choose compact csv cycle entity scores stacks strings".split()
LAUNCHER = """#!/bin/sh
set -eu
self=$(readlink -f -- "$0")
exec python3 -EBS "${self%/*}/../lib/nova/nova01.py" "$@"
"""


def populate(kit):
    lib = kit / "lib/nova"
    (lib / "llvm_backend01").mkdir(parents=True)
    (kit / "bin").mkdir()
    (kit / "examples").mkdir()
    for module in MODULES + ["llvm_backend01/" + name for name in LLVM]:
        shutil.copyfile(COMPILER / (module + ".py"), lib / (module + ".py"))
    for header in HEADERS:
        shutil.copyfile(COMPILER / (header + ".h"), lib / (header + ".h"))
    for name in EXAMPLES + ["wc", "crlf"]:
        folder = "examples/v01" if name in EXAMPLES else "alpha"
        shutil.copyfile(COMPILER / folder / (name + ".nova"), kit / "examples" / (name + ".nova"))
    shutil.copyfile(COMPILER / "alpha/KIT.md", kit / "README.md")
    launcher = kit / "bin/nova"
    launcher.write_text(LAUNCHER, encoding="ascii")
    launcher.chmod(0o755)
    files = sorted(p for p in kit.rglob("*") if p.is_file())
    manifest = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(kit)}\n"
                       for p in files)
    (kit / "SHA256SUMS").write_text(manifest, encoding="ascii")


def smoke(kit, work):
    nova = kit / "bin/nova"
    examples = kit / "examples"

    def run(*cmd, data=b""):
        proc = sp.run(cmd, input=data, capture_output=True, cwd=work, timeout=60)
        if proc.returncode or proc.stderr:
            detail = proc.stderr.decode("utf-8", "replace").strip()
            raise ValueError(f"{cmd[0]} (status {proc.returncode}): {detail}")
        return proc.stdout

    report = json.loads(run(nova, "--inspect", "--library", examples / "choose.nova"))
    if report["choose"]["returns_ref_from"] != ["a", "b"]:
        raise ValueError("unexpected --inspect result")
    for name, flags, data, expected in (("compact", [], b"", b""),
                                        ("wc", ["--stream"], b"a b\r\nc", b"1 3 6\n")):
        program = work / name
        run(nova, *flags, examples / (name + ".nova"), "-o", program)
        if run(program, data=data) != expected:
            raise ValueError(f"unexpected {name} result")


def install(dest):
    if sys.version_info < (3, 10):
        raise ValueError("Python 3.10+ required")
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(f"destination exists: {dest}")
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        work = Path(tmp)
        stage = work / "kit"
        populate(stage)
        smoke(stage, work)
        # Claim only an absent name. Replace just our own empty directory.
        dest.mkdir()
        try:
            stage.replace(dest)
        except OSError:
            dest.rmdir()
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new directory under an existing parent")
    dest = parser.parse_args().destination.absolute()
    try:
        install(dest)
    except (OSError, sp.TimeoutExpired, ValueError, KeyError) as exc:
        print(f"install_alpha: {exc}", file=sys.stderr)
        return 1
    print(f"Installed {dest / 'bin/nova'}")
    print(f"See {dest / 'README.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
