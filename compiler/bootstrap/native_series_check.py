"""Cross-check every series record against a fresh standalone process on Linux."""

from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

from series_replay import HERE, TAGS, batch, encoded


def isolated(directory):
    directory.mkdir()
    for name in ("bash", "realpath", "dirname", "basename", "awk", "gcc", "clang", "mktemp",
                 "as", "ld", "cp", "cat", "cmp", "ln", "rm"):
        (directory / name).symlink_to(shutil.which(name))
    env = {"PATH": str(directory), "LC_ALL": "C"}
    assert not shutil.which("python3", path=env["PATH"])
    return env


def builds(root, kits, programs, local=False, brief=False):
    options = ["--local"] if local else []
    if brief:
        options.append("--brief")
    env = isolated(root / "bin")
    results = []
    for tag in TAGS:
        cc = tag.split("-")[1]
        kit = kits / tag
        clean = root / (tag + " again")
        cmd = ["bash", "build_series_check.sh", *options, "--cc", cc, kit]
        sp.run([*cmd, clean], cwd=HERE, check=True, env=env, timeout=120)
        assert clean.read_bytes() == (programs / tag).read_bytes()
        p = sp.run([*cmd, clean], cwd=HERE, env=env, capture_output=True, timeout=10)
        assert p.returncode == 2 and clean.read_bytes() == (programs / tag).read_bytes()
        work = root / tag
        work.mkdir()
        sp.run(["bash", "-euc", 'source ./owner_sources.sh; owner_sources "$1"', "sources", work],
               cwd=HERE, check=True)
        for file in ("native_check_driver.c", "series_check.c", "bridge.c", "probe_arrays.h",
                     "emit_diagnostics.h"):
            shutil.copyfile(HERE / file, work / file)
        body = sp.check_output([kit / "emit"], input=(work / "check.nova").read_bytes(), timeout=30)
        (work / "lexer.c").write_bytes((kit / "prefix.h").read_bytes() + body)
        san = work / "san"
        flags = ["-std=c11", "-pedantic-errors", "-O1", "-fno-omit-frame-pointer", "-no-pie",
                 "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]
        if local:
            flags.append("-DB4_LOCAL_SCRATCH")
        if brief:
            flags.append("-DB4_BRIEF")
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
        sp.run([cc, *flags, "series_check.c", "-o", san], cwd=work, check=True, timeout=120)
        data = san.read_bytes()
        assert b"__asan_" in data and b"__ubsan_" in data
        results.extend([clean, san])
        print("identity", tag, sha256(clean.read_bytes()).hexdigest())
    # No output for a mismatched checker, a basic kit, or the wrong C toolchain.
    bad = root / "bad"
    shutil.copytree(kits / TAGS[0], bad)
    with (bad / "check").open("ab") as f:
        f.write(b"x")
    for cc, kit in (("gcc", bad), ("gcc", kits / "base-gcc"), ("clang", kits / "owner-gcc")):
        dest = root / "missing"
        p = sp.run(["bash", "build_series_check.sh", *options, "--cc", cc, kit, dest], cwd=HERE,
                   capture_output=True, env=env, timeout=120)
        assert p.returncode != 0 and not p.stdout and not dest.exists()
        assert not list(root.glob(".nova-series.*"))
    return results


def verify(root, kits, apps, brief=False):
    sensor = (HERE.parent / "versus_c/integration/sensor.nova").read_bytes()
    source = (root / "owner-gcc/generator.nova").read_bytes()
    limit = source.ljust(131072)
    files = {
        "--": sensor, "--diagnostics=json": b"fn ok(){}", "empty": b"", "utf8": b"\xe2\x82",
        "two issues": b"fn f(){return unknown}\nfn g(){g()}", "early": b"?",
        "bad\nname": b"fn f(){f()}", "late": source + b"\nfn f(",
        "max": limit, "over": limit + b" ", "over_invalid": b"\xff" + limit,
        "nul": b"fn ok(){}\0", "valid": b"fn f()->usize{return 1}",
        "array": b"fn f(){var v=Array<usize>()\nv.push(1)}",
        "quote\"\\": b"fn f()->usize{return x}", os.fsdecode(b"\xff"): b"fn f(){}",
    }
    assert len(files) == 16 and len(limit) == 131072
    folder = root / "inputs"
    folder.mkdir()
    ref = {}
    for key, raw in files.items():
        (folder / key).write_bytes(raw)
        for tag in TAGS:
            p = sp.run([kits / tag / "check"], input=raw, capture_output=True, timeout=30)
            assert not p.stdout and p.returncode in (0, 2)
            line = encoded(p.returncode, p.stderr)
            assert ref.setdefault(key, line) == line
    assert ref["max"] == ref["--"] == encoded(0, b"")
    assert b'"size"' in ref["over"] == ref["over_invalid"] and b'"utf8"' in ref["utf8"]
    names = list(files)
    groups = [names[:n] for n in range(1, 17)]
    groups += [names[i:] + names[:i] for i in range(1, 16)]
    groups += [names[::-1], ["max", "utf8", "late", "valid"] * 4, ["--"] * 16]
    for group in groups:
        assert batch(apps, folder, group, brief=brief) == [ref[name] for name in group]
    for name in ("", "missing", "."):
        group = ["utf8", name, "max", "--", name]
        assert batch(apps, folder, group, 1, brief=brief) == [ref["utf8"], encoded(1, b""), ref["max"],
                                                ref["--"], encoded(1, b"")]
    for app in apps:
        for n in (0, 17):
            p = sp.run([app, *(["--"] * n)], cwd=folder, capture_output=True, timeout=30)
            assert (p.returncode, p.stdout, p.stderr) == (
                2, b"", b'{"code":"B4_INPUT","reason":"arguments","pos":null,"span":null}\n')
        for path in ("--", "utf8"):
            with open("/dev/full", "wb") as full:
                p = sp.run([app, path], cwd=folder, stdout=full, stderr=sp.PIPE, timeout=30)
                assert p.returncode == 1 and not p.stderr
    print("verified", len(apps), "groups per build", len(groups), "decisions", sum(map(len, groups)),
          "plus IO, count and write failures")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kits", type=Path)
    opt.add_argument("programs", type=Path)
    opt.add_argument("--local", action="store_true")
    opt.add_argument("--brief", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        kit_dir = args.kits.resolve()
        apps = builds(root, kit_dir, args.programs.resolve(), args.local, args.brief)
        verify(root, kit_dir, apps, args.brief)
