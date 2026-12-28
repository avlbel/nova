"""Install B4 with explicit column packing. Requires trusted ordinary kits with check-series."""
from argparse import ArgumentParser
from itertools import product
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess as sp
from tempfile import TemporaryDirectory

from column_check import LIMIT, SITE, strip
from column_cost import CC, MODES, sources
from pack_install import TOO_LARGE
from series_install import HERE, SOURCES, TOOLS, contents, digest
from unify_check import FLAG, invoke

PACK = "--pack-columns"
SERIES = "--with-series"
SPLIT = "--split-steps"

# Inputs 1..5 are check, probe, restored, audit, first generation. A trailing newline
# changes the bytes, but GCC and Clang could still accept the altered module.
SEED = r"""#!/usr/bin/env bash
set -euo pipefail
shopt -s nullglob
calls=("$TRACE"/*.in)
n=$((${#calls[@]}+1))
cat > "$TRACE/$n.in"
[[ $# == 1 && $1 == --diagnostics=json ]]
if [[ $FAULT == stop-$n ]]; then echo "stopped $n" >&2; exit 93; fi
if [[ $FAULT == empty-$n ]]; then exit 0; fi
"$ISSUER" "$@" < "$TRACE/$n.in" > "$TRACE/$n.out"
cat "$TRACE/$n.out"
if [[ $FAULT == drift-$n ]]; then echo; fi
"""

# Save the actual inputs to each compilation without changing filenames in C.
DRIVER = r"""#!/usr/bin/env bash
set -euo pipefail
for arg in "$@"; do
    case "$arg" in
        step[234])
            cp lexer.c "$TRACE/$arg.c"
            "$REAL_CC" "$@"
            cp "$arg" "$TRACE/$arg"
            exit 0 ;;
    esac
done
exec "$REAL_CC" "$@"
"""


def executable(path, text):
    path.write_text(text)
    path.chmod(0o700)


def controls(kits, profile, cc, split, series=True):
    """Reuse the unmodified installation and both measurements of the split emitter."""
    kit = kits / f"{profile}-{cc}"
    files = contents(kit)
    parts = ("emit", "check", "prefix.h", "c11.sh", "check-series")
    assert set(files) == {*parts, "SHA256SUMS"}
    for run in ("first", "repeat"):
        data = json.loads((HERE / "split-cost" / run / "builds.json").read_text())["builds"]
        name = f"{profile}_{cc}_" + ("split" if split else "original")
        prior = data[name]["prior"].encode()
        assert prior == (kit / "SHA256SUMS").read_bytes()
        manifest = data[name]["manifest"].encode()
        if series:
            manifest += prior.splitlines(keepends=True)[-1]
        assert manifest.split()[0].decode() == data[name]["binary"][1]
        if run == "first":
            expected = manifest
        assert manifest == expected
    return expected, {p: files[p][1] for p in files if series or p != "check-series"}


def compare(dest, target, control):
    manifest, permissions = control
    assert (dest / "SHA256SUMS").read_bytes() == manifest
    files = contents(dest)
    assert {k: x for k, (_, x) in files.items()} == permissions
    modes = {k: stat.S_IMODE((dest / k).stat().st_mode) for k in files}
    dest.rename(target)
    assert contents(target) == files
    assert {k: stat.S_IMODE((target / k).stat().st_mode) for k in files} == modes
    return files["emit"][0], files["SHA256SUMS"][0]


def verify(root, kits):
    tools = root / "tools"
    tools.mkdir()
    for name in TOOLS.split():
        if name in CC:
            executable(tools / name, DRIVER)
        else:
            (tools / name).symlink_to(shutil.which(name))
    assert not any(shutil.which(x, path=str(tools)) for x in ("git", "python", "python3"))
    source = root / r"moved \tree"
    source.mkdir()
    shutil.copyfile(HERE.parent / "runtime01.h", root / "runtime01.h")
    for pattern in [*SOURCES.split(), "column_pack.sh", "split_body.c"]:
        for item in HERE.glob(pattern):
            shutil.copyfile(item, source / item.name)
    seed = root / "log calls"
    executable(seed, SEED)
    trace = root / "trace"
    dest = root / r"new \target"

    def run(args, issuer, cc="gcc", status=0, fault="", target=dest):
        if trace.exists():
            shutil.rmtree(trace)
        trace.mkdir()
        cmd = ["bash", "build_b4.sh", *args, "--cc", cc]
        if issuer:
            env = dict(PATH=str(tools), LC_ALL="C", TRACE=str(trace), ISSUER=str(issuer),
                       REAL_CC=shutil.which(cc), FAULT=fault)
            cmd += ["--seed", seed]
        else:
            env = dict(os.environ, LC_ALL="C", PYTHONDONTWRITEBYTECODE="1")
        p = sp.run([*cmd, target], cwd=source if issuer else HERE, capture_output=True,
                   timeout=300, env=env)
        assert not list(root.glob(".nova-b4.*"))
        assert p.returncode == status and not p.stdout, (args, fault, p.returncode, p.stderr[:300])
        if status:
            if target == dest:
                assert not os.path.lexists(dest)
            assert not list(trace.glob("step*.c"))
        else:
            assert not p.stderr, p.stderr[:300]
        return p.stderr

    def inputs():
        return [p.read_bytes() for p in sorted(trace.glob("*.in"))]

    for profile, split in product(MODES, (0, 1)):
        modules = root / f"{profile}-{split}"
        raw = sources(modules, profile, split).read_bytes()
        check = (modules / "check.nova").read_bytes()
        prefix = (modules / "prefix.h").read_bytes()
        opts = ["--profile", profile, SERIES] + ([SPLIT] if split else [])
        for cc in CC:
            key = f"{profile}-{cc}"
            issuer = kits / key / "emit"
            ref = controls(kits, profile, cc, split)
            run([PACK, *opts], issuer, cc)
            new = root / f"issued {key} {split}"
            ids = compare(dest, new, ref)
            keep = {int(r) for r, _ in SITE.findall((trace / "2.out").read_bytes())}
            packed = strip(raw, keep)
            assert len(packed) < len(raw)
            order = [check, strip(raw), packed, raw, packed]
            assert inputs() == order
            assert len({digest(trace / f"{n}.out") for n in (3, 4, 5)}) == 1
            # At every generation use the original, unshortened generator as oracle.
            last = 3 if profile == "owner" else 4
            app = issuer
            for n in range(2, last + 1):
                expected = invoke(app, raw, FLAG)
                assert expected[0] == 0
                assert (trace / f"step{n}.c").read_bytes() == prefix + expected[1]
                app = trace / f"step{n}"
            assert digest(trace / f"step{last-1}") == digest(app) == ids[0]
            print("match", key, split, len(packed), *ids, flush=True)
            if key == "counter-gcc" and split:
                largest = order

    # The largest input is counter with both phases.
    opts = ["--profile", "counter", SPLIT, SERIES]
    args = [*opts, PACK]
    order = largest
    check, naive, packed, raw, _ = order
    issuer = root / "issued counter-gcc 1" / "emit"
    ref = controls(kits, "counter", "gcc", True)
    run(args, None)
    compare(dest, root / "from python", ref)
    run([arg for arg in args if arg != SERIES], issuer)
    assert inputs() == order
    compare(dest, root / "from self", controls(kits, "counter", "gcc", True, series=False))
    print("python with series and self without series match", flush=True)

    for bad in ([PACK], [PACK, "--profile", "base"], [PACK, "--profile", "discard"],
                [*args, PACK], [*opts, PACK+"=1"]):
        run(bad, issuer, status=2)
        assert not inputs()
    occupied, link = root / "occupied", root / "link"
    occupied.write_bytes(b"keep")
    link.symlink_to("missing")
    for path in (occupied, link):
        run(args, issuer, status=2, target=path)
        assert not inputs() and occupied.read_bytes() == b"keep" and os.readlink(link) == "missing"
    print("invalid options and occupied paths refused")

    for n in range(1, 6):
        err = run(args, issuer, status=93, fault=f"stop-{n}")
        assert err == f"stopped {n}\n".encode() and inputs() == order[:n]
    for fault in ("empty-1", "empty-2", "drift-3", "drift-4", "drift-5"):
        run(args, issuer, status=1, fault=fault)
        assert inputs() == order[:int(fault[-1])]
    print("check probe restored audit repeat, failures and changed C refused")

    tail = source / "owner_emit.nova"
    original = tail.read_bytes()
    marker = b"fn owner_storage("
    assert original.count(marker) == raw.count(marker) == 1
    space = b" " * (LIMIT + 1 - len(raw))
    tail.write_bytes(original.replace(marker, space + marker))
    long = raw.replace(marker, space + marker)
    fit = raw.replace(marker, space[1:] + marker)
    assert len(fit) == LIMIT and len(long) == LIMIT + 1
    assert invoke(issuer, fit, FLAG) == invoke(issuer, raw, FLAG)
    assert invoke(issuer, long, FLAG) == (2, b"", TOO_LARGE)
    assert run(opts, issuer, status=2) == TOO_LARGE and inputs() == [check, long]
    run(args, issuer)
    got = inputs()
    assert len(got) == 5 and got[:3] == [check, naive, packed] and got[4] == packed
    audit = got[3]
    assert len(naive) < len(audit) <= LIMIT
    for a, b, c in zip(long.split(b"\n"), packed.split(b"\n"), audit.split(b"\n"), strict=True):
        assert c == (b" " + b if a != b and b else a.lstrip(b" \t"))
    assert digest(trace / "2.out") == digest(trace / "4.out")
    assert digest(trace / "3.out") == digest(trace / "5.out")
    compare(dest, root / "rescued", ref)
    print("direct limit", LIMIT, "plain +1 refused, explicit +1 recovered", flush=True)

    site = b"        if nodes[i].kind == 7 { count = count + 1 }"
    assert original.count(site) == raw.count(site) == 1
    tail.write_bytes(original.replace(site, b" " * LIMIT + site))
    assert run(args, issuer, status=2) == TOO_LARGE
    got = inputs()
    assert got[:2] == order[:2] and len(got) == 3 and len(got[2]) > LIMIT
    tail.write_bytes(original.replace(marker, marker + b" " * LIMIT))
    assert run(args, issuer, status=2) == TOO_LARGE
    got = inputs()
    assert len(got) == 2 and got[0] == check and len(got[1]) > LIMIT
    print("oversize probe and restored generator refused")

    tail.write_bytes(original)
    (source / "column_pack.sh").unlink()
    run(opts, issuer)
    assert inputs() == [check, raw]
    compare(dest, root / "without packer", ref)
    print("ordinary installation independent of packer")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kits", type=Path)
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        root = Path(work) / r"columns \test"
        root.mkdir()
        verify(root, parser.parse_args().kits.resolve(strict=True))
