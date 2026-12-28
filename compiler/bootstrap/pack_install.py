"""Reissue owner with a raw generator beyond the B4 input limit, without Python on PATH."""
from argparse import ArgumentParser
import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from series_install import HERE, SOURCES, TOOLS, contents

MAXIMUM = 131072
TOO_LARGE = b'{"code":"B4_INPUT","reason":"size","pos":null,"span":null}\n'


def verify(root, kits):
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
        for path in HERE.glob(pattern):
            shutil.copyfile(path, source / path.name)
    shutil.copyfile(HERE / "pack_check.sh", source / "pack_check.sh")
    tail = source / "owner_emit.nova"
    original = tail.read_bytes()
    assert original.endswith(b"\n")

    def texts(tag):
        folder = root / tag
        folder.mkdir()
        sp.run(["bash", "-euc", 'source ./owner_sources.sh; owner_sources "$1"', "sources", folder],
               cwd=source, check=True, timeout=15, env=env)
        return tuple((folder / filename).read_bytes() for filename in
                     ("owner-raw.nova", "generator.nova", "check.nova"))

    raw, packed, checker = texts("ordinary")
    assert len(packed) < len(raw) and len(packed) <= MAXIMUM
    print("bytes", len(raw), len(packed), "spare", MAXIMUM - len(packed), flush=True)
    extra = b"//" + b"x" * max(500, MAXIMUM - len(raw)) + b"\n"
    tail.write_bytes(original + extra)
    full, short, check = texts("comment")
    assert full == raw + extra and short == packed + b"\n" and check == checker
    assert len(full) > MAXIMUM
    for cc in ("gcc", "clang"):
        kit = kits / ("owner-" + cc)
        dest = root / ("kit-" + cc)
        command = ["bash", "build_b4.sh", "--with-series", "--profile", "owner",
                   "--cc", cc, "--seed", kits / ("base-" + cc) / "emit"]
        sp.run([*command, dest], cwd=source, env=env, check=True, timeout=240)
        assert contents(kit) == contents(dest)
        print(cc, "same owner", contents(kit)["SHA256SUMS"][0], flush=True)

        def invoke(data):
            p = sp.run([dest / "emit", "--diagnostics=json"], input=data,
                       capture_output=True, timeout=30, env=env)
            return p.returncode, p.stdout, p.stderr

        # The installed compiler never packs its input, even its own sources.
        refuse = 2, b"", TOO_LARGE
        assert invoke(full) == refuse
        fit = packed.ljust(MAXIMUM)
        result = invoke(packed)
        assert result[0] == 0 and result[1] and not result[2]
        assert invoke(fit) == invoke(short) == result
        assert invoke(fit + b" ") == refuse
        tail.write_bytes(original + b" " * (MAXIMUM - len(packed)) + b"\n")
        _, long_source, small_check = texts("large-" + cc)
        assert long_source == fit + b"\n" and small_check == checker
        failed = root / ("oversize-" + cc)
        p = sp.run([*command, failed], cwd=source, env=env, capture_output=True, timeout=240)
        assert (p.returncode, p.stdout, p.stderr) == refuse
        assert not os.path.lexists(failed) and not list(root.glob(".nova-b4.*"))
        tail.write_bytes(original + extra)

    args = [kits / f"{profile}-{cc}" for profile in ("base", "owner") for cc in ("gcc", "clang")]
    # The audit also needs wc. This is separate from the seed-only installation above.
    sp.run(["bash", "pack_check.sh", *args], cwd=source, check=True, timeout=240)
    print("oversize", len(full), len(short), "limit", MAXIMUM, "accepted, +1 rejected")


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("kits", type=Path)
    if not __debug__:
        p.error("keep assertions")
    with TemporaryDirectory() as work:
        verify(Path(work), p.parse_args().kits.resolve(strict=True))
