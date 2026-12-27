"""Reissue optional installed batch checkers from trusted B4 seeds without Python on PATH."""

from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

from series_replay import HERE, TAGS

TOOLS = "bash basename cat clang cmp cp dirname gcc ld as mkdir mktemp mv realpath rm sha256sum awk"
SOURCES = """*.nova emit_driver.c native_check_driver.c series_check.c bridge.c probe_arrays.h
emit_diagnostics.h emit_runtime.h views_runtime.h arithmetic_runtime.h *_sources.sh
build_b4.sh variant_chain.sh pack_owner.sh c11.sh"""


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def contents(folder):
    assert not folder.is_symlink()
    paths = list(folder.iterdir())
    assert all(p.is_file() and not p.is_symlink() for p in paths)
    sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=folder, check=True)
    return {p.name: (digest(p), os.access(p, os.X_OK)) for p in paths}


def check(root, old, kits):
    tools = root / "tools"
    tools.mkdir()
    for name in TOOLS.split():
        (tools / name).symlink_to(shutil.which(name))
    env = {"LC_ALL": "C", "PATH": str(tools)}
    assert not any(shutil.which(name, path=env["PATH"]) for name in ("python", "python3", "git"))
    source = root / "moved bootstrap"
    source.mkdir()
    shutil.copyfile(HERE.parent / "runtime01.h", root / "runtime01.h")
    for pattern in SOURCES.split():
        for p in HERE.glob(pattern):
            shutil.copyfile(p, source / p.name)

    def invoke(dest, *args):
        p = sp.run(["bash", "build_b4.sh", *args, dest], cwd=source, capture_output=True,
                   timeout=300, env=env)
        assert not list(root.glob(".nova-b4.*"))
        return p

    archived = (HERE / "diagnostic-results/profile-install.txt").read_text().splitlines()
    for row in archived[:6]:
        op, key, fingerprint = row.split()
        assert op == "match" and contents(old / key)["SHA256SUMS"][0] == fingerprint
    log = (HERE / "diagnostic-results/series-combined.txt").read_text().splitlines()
    refs = {tag: sha for _, tag, sha in map(str.split, log[:4])}
    for tag in TAGS:
        profile, cc = tag.split("-")
        kit = kits / tag
        files = contents(kit)
        previous = contents(old / tag)
        assert set(files) == set(previous) | {"check-series"}
        assert all(files[k] == v for k, v in previous.items() if k != "SHA256SUMS")
        extra = (refs[tag] + "  check-series\n").encode()
        assert (kit / "SHA256SUMS").read_bytes() == (old / tag / "SHA256SUMS").read_bytes() + extra
        assert files["check-series"] == (refs[tag], True)
        for issuer in ("base-gcc", "base-clang", profile + "-gcc", profile + "-clang"):
            seed = (old if issuer.startswith("base") else kits) / issuer / "emit"
            dest = root / "new kit"
            p = invoke(dest, "--cc", cc, "--seed", seed, "--with-series", "--profile", profile)
            assert p.returncode == 0 and not p.stderr and not p.stdout, (issuer, tag, p)
            moved = root / f"{issuer} into {tag}"
            dest.rename(moved)
            assert contents(moved) == files
            paths = [HERE.parent / "versus_c/integration/sensor.nova",
                     HERE.parent / "versus_c/stream/work.nova"]
            reply = sp.run([moved / "check-series", *paths], cwd=root, env=env,
                           capture_output=True, timeout=30)
            assert (reply.returncode, reply.stdout, reply.stderr) == (0, b"0\n0\n", b"")
        print(tag, "x4", files["SHA256SUMS"][0], flush=True)

    # Tampering in a private copy must be detectable by the kit manifest.
    target = moved / "check-series"
    with target.open("ab") as stream:
        stream.write(b"x")
    assert sp.run(["sha256sum", "--check", "--strict", "SHA256SUMS"],
                  cwd=moved, capture_output=True).returncode == 1
    print("changed binary detected")
    flag = "--with-series"
    opts = [flag, "--profile", "owner"]
    seeded = [*opts, "--seed", old / "base-gcc/emit"]
    occupied = root / "occupied"
    occupied.write_bytes(b"keep")
    link = root / "link"
    link.symlink_to("dangling")
    for path in (occupied, link):
        assert invoke(path, *seeded).returncode == 2
        assert occupied.read_bytes() == b"keep" and os.readlink(link) == "dangling"
    print("occupied and dangling preserved")
    for args in ([flag], [flag, "--profile", "base"], [*opts, flag],
                 [*opts, "--seed", "/bin/true"], [*opts, "--seed", "/bin/false"]):
        p = invoke(dest, *args)
        assert p.returncode and not p.stdout and not os.path.lexists(dest)
    print("rejected 5 invalid selections or seeds")
    (tools / "gcc").rename(tools / "real-gcc")
    stub = tools / "gcc"
    stub.write_text("""#!/usr/bin/env bash
for arg in "$@"; do
    if [[ $arg == series_check.c ]]; then echo late >&2; exit 23; fi
done
exec real-gcc "$@"
""")
    stub.chmod(0o700)
    p = invoke(dest, *seeded)
    assert (p.returncode, p.stdout, p.stderr) == (23, b"", b"late\n") and not os.path.lexists(dest)
    print("late failure left no installation")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("old", type=Path)
    opt.add_argument("kits", type=Path)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.old.resolve(), args.kits.resolve())
