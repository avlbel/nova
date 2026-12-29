"""Failure injection for --split-check. Supply trusted ordinary kits with check-series."""
from argparse import ArgumentParser
import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from check_install import target as kit_target
from column_check import LIMIT, SITE, strip
from column_cost import sources
from column_install import PACK, SEED, SERIES, SPLIT, compare, executable
from pack_install import TOO_LARGE
from series_install import HERE, SOURCES, TOOLS, digest
from unify_check import FLAG, invoke

CHECK = "--split-check"
PROFILE = ["--profile", "counter"]
PLAIN = [*PROFILE, CHECK, SPLIT, SERIES]
PACKED = [*PLAIN, PACK]
STEPS = ["step2", "step3", "step4"]

# Corrupt the retained reference only after it has passed the first comparison.
# Appending a byte to step3 still leaves a runnable ELF.
DRIVER = r"""#!/usr/bin/env bash
set -euo pipefail
out=${!#}
echo "$out" >> "$TRACE/cc"
if [[ $out == kit/"$FAULT" ]]; then echo "late $out" >&2; exit 23; fi
if [[ $out == step4 ]]; then
    case "$FAULT" in
        check-2.c|generator-2.c|step3) echo >> "$FAULT" ;;
    esac
fi
exec "$REAL_CC" "$@"
"""

MARKERS = {
    "native_check.nova": ("    let plan = CallBudget ",),
    "split_body.c": ("    S_Step step = fn_profile_begin(", "        step = fn_profile_finish(",
                     "    RELEASE(codes);", "    RELEASE(answers);", "    RELEASE(tokens);"),
    "native_check_driver.c": ("    ARRAY(ranges, ", "    int status = fn_profile_accept(",
                              "    RELEASE(info);", "    return status;"),
}


def verify(root, kits):
    tools, source, trace = root / "tools", root / "source", root / "trace"
    tools.mkdir()
    source.mkdir()
    for name in TOOLS.split():
        if name == "gcc":
            executable(tools / name, DRIVER)
        else:
            (tools / name).symlink_to(shutil.which(name))
    shutil.copyfile(HERE.parent / "runtime01.h", root / "runtime01.h")
    for pattern in [*SOURCES.split(), "column_pack.sh", "split_body.c"]:
        for item in HERE.glob(pattern):
            shutil.copyfile(item, source / item.name)

    seed, dest = root / "seed", root / "new kit"
    executable(seed, SEED)
    issuer = kits / "counter-gcc/emit"

    def run(fault, status, inputs=(), cc=(), args=PACKED, target=dest, cwd=source):
        if trace.exists():
            shutil.rmtree(trace)
        trace.mkdir()
        (trace / "cc").touch()
        env = dict(PATH=str(tools), LC_ALL="C", TRACE=str(trace), ISSUER=str(issuer),
                   REAL_CC=shutil.which("gcc"), FAULT=fault, TMPDIR=str(root))
        cmd = ["bash", "build_b4.sh", "--seed", seed, "--cc", "gcc", *args, target]
        p = sp.run(cmd, cwd=cwd, capture_output=True, timeout=300, env=env)
        assert p.returncode == status and not p.stdout, (fault, p.returncode, p.stdout, p.stderr)
        assert not list(root.glob(".nova-b4.*")) and not list(root.glob(".nova-series.*"))
        assert [x.read_bytes() for x in sorted(trace.glob("*.in"))] == list(inputs), fault
        assert (trace / "cc").read_text().splitlines() == list(cc), fault
        if status:
            assert not os.path.lexists(dest)
        return p.stderr

    def usage(args, path=dest):
        err = run("usage", 2, args=args, target=path)
        assert err.startswith(b"usage: ") and CHECK.encode() in err and err.count(b"\n") == 1

    for bad in ([CHECK], [CHECK, "--profile", "base"], [CHECK, "--profile", "unknown"],
                [*PROFILE, CHECK, CHECK], [*PROFILE, CHECK + "=1"]):
        usage(bad)
    occupied, folder, link = root / "occupied", root / "folder", root / "link"
    occupied.write_bytes(b"keep")
    folder.mkdir()
    (folder / "keep").write_bytes(b"untouched")
    link.symlink_to("missing")
    for path in ("", occupied, folder, link):
        usage([*PROFILE, CHECK], path)
        assert occupied.read_bytes() == b"keep" and list(folder.iterdir()) == [folder / "keep"]
        assert (folder / "keep").read_bytes() == b"untouched" and os.readlink(link) == "missing"
    print("usage 2 before seed: 5 invalid options, empty path, file, directory, dangling link")

    for name, markers in MARKERS.items():
        lines = (source / name).read_text().splitlines(keepends=True)
        for marker in markers:
            line, = [s for s in lines if s.startswith(marker)]
            for count in (0, 2):
                with TemporaryDirectory(dir=root) as work:
                    copy = shutil.copytree(source, Path(work), dirs_exist_ok=True)
                    (copy / name).write_text("".join(lines).replace(line, line * count))
                    assert not run(marker, 2, args=[*PROFILE, CHECK], cwd=copy)
        print(name, len(markers), "markers removed and doubled: 2 before seed")

    # Simulate loss of the shared file between the two consumers. No regeneration.
    for damage in ("rm", ": >"):
        copy = shutil.copytree(source, root / ("missing" if damage == "rm" else "empty"))
        path = copy / "split_sources.sh"
        original = path.read_text().replace("split_sources() {", "original_split_sources() {")
        path.write_text(original + f'\nsplit_sources() {{ original_split_sources "$1"; '
                        f'{damage} "$1/phase-pair.nova"; }}\n')
        assert not run("pair", 2, cwd=copy)
    print("missing and empty shared phase pair: 2 before seed")

    modules = root / "modules"
    raw = sources(modules, "counter", 1).read_bytes()
    check = (modules / "common.nova").read_bytes() + (modules / "phase-pair.nova").read_bytes()
    naive = strip(raw)
    probe = invoke(issuer, naive, FLAG)
    assert probe[0] == 0
    packed = strip(raw, {int(r) for r, _ in SITE.findall(probe[1])})
    order = [check, naive, packed, raw, packed]
    for args, sequence in ((PLAIN, [check, raw]), (PACKED, order)):
        for n in range(1, len(sequence) + 1):
            err = run(f"stop-{n}", 93, sequence[:n], args=args)
            assert err == f"stopped {n}\n".encode()
            err = run(f"empty-{n}", 1, sequence[:n], args=args)
            if n in (3, 4):
                assert err.startswith(b"cmp: EOF on ") and err.count(b"\n") == 1
            else:
                assert not err
        print("seed inputs", len(sequence), "stop 93 and empty 1 at each call")
    for n in (3, 4, 5):
        err = run(f"drift-{n}", 1, order[:n])
        assert err.startswith(b"cmp: EOF on ") and err.count(b"\n") == 1
    print("changed restored, audit and repeat C: 1")

    def pad(name, marker, original):
        before = (HERE / name).read_bytes()
        assert before.count(marker) == original.count(marker) == 1
        prefix = b" " * (LIMIT + 1 - len(original))
        (source / name).write_bytes(before.replace(marker, prefix + marker))
        long = original.replace(marker, prefix + marker)
        assert len(long) == LIMIT + 1
        assert invoke(issuer, long, FLAG) == (2, b"", TOO_LARGE)
        assert invoke(issuer, original.replace(marker, prefix[1:] + marker), FLAG)[0] == 0
        return long

    probe_long = pad("owner_emit.nova", b"owner_storage(nodes:", naive)
    assert run("oversize-probe", 2, [check, probe_long]) == TOO_LARGE
    site = b"        if nodes[i].kind == 7 { count = count + 1 }"
    restored = pad("owner_emit.nova", site, packed)
    assert run("oversize-restored", 2, [check, naive, restored]) == TOO_LARGE
    print("probe +1 and restored +1: 2 at calls 2 and 3")

    long = pad("owner_emit.nova", b"fn owner_storage(", raw)
    assert run("oversize", 2, [check, long], args=PLAIN) == TOO_LARGE
    audit = b"\n".join(b" " + b if a != b and b else a.lstrip(b" \t")
                      for a, b in zip(long.split(b"\n"), packed.split(b"\n"), strict=True))
    assert len(naive) < len(audit) <= LIMIT
    final = [*STEPS, "kit/check", "kit/check-series"]
    assert not run("recovery", 0, [check, naive, packed, audit, packed], final)
    assert digest(trace / "2.out") == digest(trace / "4.out")
    assert digest(trace / "3.out") == digest(trace / "5.out")
    ids = compare(dest, root / "recovered", kit_target(kits, "counter-gcc", True, True, True))
    print("generator +1 plain 2, packed recovered", *ids)

    # Check alone, then two oversized modules. No generator probe in either case.
    shutil.copyfile(HERE / "owner_emit.nova", source / "owner_emit.nova")
    excess = pad("native_check.nova", b"    if step.status != 0 || heads.len", check)
    assert len(strip(excess)) < LIMIT
    for args in ([*PROFILE, CHECK, SERIES, PACK], PACKED):
        assert run("oversize-check", 2, [excess], args=args) == TOO_LARGE
    shutil.copyfile(HERE / "native_check.nova", source / "native_check.nova")
    print("check +1 with packing, both emit variants: 2, unchanged input and no probe")

    for fault, shorter in (("check-2.c", b"check-4.c"), ("generator-2.c", b"generator-4.c"),
                           ("step3", b"step4")):
        err = run(fault, 1, order, STEPS)
        assert err.startswith(b"cmp: EOF on ") and shorter in err and err.count(b"\n") == 1
        print("changed", fault, "refused at", shorter.decode(), 1)
    for i, app in enumerate(("check", "check-series"), 4):
        assert run(app, 23, order, final[:i]) == f"late kit/{app}\n".encode()
        print("late", app, 23)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kits", type=Path)
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        verify(Path(work), parser.parse_args().kits.resolve(strict=True))
