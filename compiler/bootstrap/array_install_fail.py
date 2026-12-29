"""Проверка отказов --array-shrink. Нужны доверенные комплекты A и B с серией."""
from argparse import ArgumentParser
from collections import Counter
from itertools import permutations
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from column_check import SITE, strip
from column_install import PACK, SEED, SERIES, SPLIT, executable
from native_time import stamp
from series_install import HERE, SOURCES, TOOLS, contents

TAG = "counter-gcc"
ARRAY = "--array-shrink"
CHECK = "--split-check"
PROFILE = ["--profile", "counter"]
UNPACKED = [*PROFILE, ARRAY, SPLIT, CHECK, SERIES]
PACKED = [*UNPACKED, PACK]
BATCH = [ARRAY, CHECK, "--local", "--brief"]
EXTRA = ["array_sources.sh", "array_method.nova", "array_emit.nova"]
FINAL = ["step2", "step3", "step4", "kit/check", "kit/check-series"]

# Все десять позиций в двух преобразованиях array_sources.sh.
MARKERS = {
    "scalar.nova": ("fn push_shape(", '    if !spells(text, tokens[nodes[begin + 1].data], "push")'),
    "locals.nova": ("            if mode >= 12 && push_shape(",
                    "                if link == 0 || local[link - 1] <= marker",
                    "                info[end] = Inference ",
                    "                        if mode >= 12 && s.kind == 10 && push_shape("),
    "emit.nova": ("            let push = mode >= 12 && s.kind == 10",
                  "            if push {", "                if push {",
                  "                    if link == 0 || !push_c("),
}

# При отказе GCC оставляем неполный файл. При позднем конфликте путь занимает
# другой процесс между проверкой назначения и публикацией готового результата.
DRIVER = r"""#!/usr/bin/env bash
set -euo pipefail
out=${!#}
echo "$out" >> "$TRACE/cc"
if [[ $FAULT == "fail-$out" ]]; then
    echo unfinished > "$out"
    echo "stopped $out" >&2
    exit 23
fi
if [[ $out == step4 ]]; then
    case "$FAULT" in
        check-2.c|generator-2.c|step3) echo >> "$FAULT" ;;
    esac
fi
if [[ $FAULT == occupied && ( $out == kit/check-series || $out == series ) ]]; then
    echo keep > "$DEST"
fi
exec "$REAL_CC" "$@"
"""


def inputs(work, issuer, matrix):
    """Сверяем модули до и после упаковки с данными опыта до установки."""
    work.mkdir()
    script = r"""
source ./counter_sources.sh
counter_sources "$1"
source ./array_sources.sh
array_sources "$1" counter
source ./split_sources.sh
split_sources "$1"
source ./check_split_sources.sh
check_split_sources "$1" split
"""
    sp.run(["bash", "-euc", script, "inputs", work], cwd=HERE, check=True, timeout=30)
    check = (work / "check.nova").read_bytes()
    raw = (work / "generator.nova").read_bytes()
    assert stamp(check) == matrix["e1c1p0"]["check.nova"]
    assert stamp(raw) == matrix["e1c1p0"]["generator.nova"]
    probe = strip(raw)
    body = sp.check_output([issuer, "--diagnostics=json"], input=probe, timeout=30)
    packed = strip(raw, {int(r) for r, _ in SITE.findall(body)})
    assert stamp(packed) == matrix["e1c1p1"]["generator.nova"]
    return [check, probe, packed, raw, packed]


def verify(root, a, b, refs=None, *, dual=False, front=False):
    assert sum((refs is not None, dual, front)) <= 1
    old, plain, split = a / TAG, b / TAG, b / (TAG + "-e1c1p1")
    before = {kit: contents(kit) for kit in (old, plain, split)}
    if refs is None and not dual and not front:
        previous = json.loads((HERE / "check-install-results/matrix.json").read_text())
        manifest, = [r["manifest"] for r in previous if r["tag"] == TAG and r["options"] == [SERIES]]
        matrix = json.loads((HERE / "array-change/matrix.json").read_text())[TAG]
    else:
        if dual or front:
            from dual_check import DATA, matrices
            data = matrices(HERE / "front-order" if front else DATA)[1]
        else:
            from loan_install import references
            data = references(refs)
        manifest = data["B-plain"][TAG]["e0c0p0"]["SHA256SUMS"][1]
        matrix = data["B"][TAG]
    assert before[old]["SHA256SUMS"][0] == manifest
    for kit, mode in ((plain, "e0c0p0"), (split, "e1c1p1")):
        assert before[kit].keys() == before[old].keys()
        for name in before[kit]:
            assert stamp((kit / name).read_bytes()) == matrix[mode][name]
            assert before[kit][name][1] == before[old][name][1]

    tools, source, trace = root / "tools", root / "sources", root / "trace"
    tools.mkdir()
    source.mkdir()
    for name in set(TOOLS.split()) - {"clang"} | {"ln"}:
        if name == "gcc":
            executable(tools / name, DRIVER)
        else:
            (tools / name).symlink_to(shutil.which(name))
    shutil.copyfile(HERE.parent / "runtime01.h", root / "runtime01.h")
    for pattern in [*SOURCES.split(), "column_pack.sh", "split_body.c", "build_series_check.sh"]:
        for item in HERE.glob(pattern):
            shutil.copyfile(item, source / item.name)
    issuer = old / "emit"
    order = inputs(root / "modules", issuer, matrix)
    seed, dest = root / "seed", root / "new result"
    executable(seed, SEED)
    build = ["build_b4.sh", "--seed", seed, "--cc", "gcc"]
    batch = ["build_series_check.sh"]
    install = [*build, *PACKED]
    separate = [*batch, *BATCH, split]
    counts = Counter()

    def run(cmd, status=2, calls=(), cc=(), fault="", target=dest):
        if trace.exists():
            shutil.rmtree(trace)
        trace.mkdir()
        (trace / "cc").touch()
        env = dict(PATH=str(tools), LC_ALL="C", TRACE=str(trace), ISSUER=str(issuer),
                   REAL_CC=shutil.which("gcc"), FAULT=fault, TMPDIR=str(root), DEST=str(target))
        p = sp.run(["bash", *cmd, target], cwd=source, capture_output=True, timeout=300, env=env)
        assert p.returncode == status and not p.stdout, (cmd, fault, p.returncode, p.stdout, p.stderr)
        assert not list(root.glob(".nova-*")), cmd
        assert [x.read_bytes() for x in sorted(trace.glob("*.in"))] == list(calls), (cmd, fault)
        assert (trace / "cc").read_text().splitlines() == list(cc), (cmd, fault)
        if status and fault != "occupied":
            assert not os.path.lexists(dest)
        counts[status] += 1
        return p.stderr

    def usage(cmd, target=dest):
        err = run(cmd, target=target)
        assert err.startswith(b"usage: ") and ARRAY.encode() in err and err.count(b"\n") == 1

    for args in ([ARRAY], [ARRAY, "--profile", "base"], [ARRAY, "--profile", "wrong"],
                 [*PROFILE, ARRAY, ARRAY], [*PROFILE, ARRAY + "=1"], [*PROFILE, ARRAY, *PROFILE],
                 [*PROFILE, ARRAY, "--seed", source / "array_sources.sh"]):
        usage([*build, *args])
    for flags in permutations(BATCH):
        if list(flags) != BATCH:
            usage([*batch, *flags, split])
    for flag in BATCH:
        usage([*batch, *BATCH, flag, split])
    usage([*batch, ARRAY + "=1", split])
    usage([*batch, ARRAY])
    usage([*batch, "--cc", "gcc", *BATCH, split])
    print("usage 2: 7 main, 23 wrong orders and 7 other standalone arguments")

    file, folder, link = root / "file", root / "folder", root / "link"
    file.write_bytes(b"keep")
    folder.mkdir()
    (folder / "keep").write_bytes(b"untouched")
    link.symlink_to("missing")
    for cmd in (install, separate):
        for target in ("", file, folder, link):
            usage(cmd, target)
            assert file.read_bytes() == b"keep" and list(folder.iterdir()) == [folder / "keep"]
            assert (folder / "keep").read_bytes() == b"untouched" and os.readlink(link) == "missing"
    print("both builders preserved file, directory and dangling link, rejected empty destination")

    for name, markers in MARKERS.items():
        path = source / name
        original = path.read_text()
        for marker in markers:
            line, = [s for s in original.splitlines(keepends=True) if s.startswith(marker)]
            for count in (0, 2):
                path.write_text(original.replace(line, line * count))
                assert not run(install) and not run(separate)
        path.write_text(original)
        print(name, len(markers), "markers removed and doubled in both builders: 2 before GCC")
    for name in EXTRA:
        (source / name).rename(root / name)
        for cmd in (install, separate):
            err = run(cmd, 1)
            assert name.encode() in err and b"No such file" in err, err
        (root / name).rename(source / name)
    print("3 missing sources in both builders: 1 before GCC")

    for cmd, seq in (([*build, *UNPACKED], [order[0], order[3]]), (install, order)):
        for n in range(1, len(seq) + 1):
            err = run(cmd, 93, seq[:n], fault=f"stop-{n}")
            assert err == f"stopped {n}\n".encode()
            err = run(cmd, 1, seq[:n], fault=f"empty-{n}")
            if n in (3, 4):
                assert err.startswith(b"cmp: EOF on ") and err.count(b"\n") == 1
            else:
                assert not err
        print("seed inputs", len(seq), "stop 93 and empty 1 at each call")
    for n in (3, 4, 5):
        err = run(install, 1, order[:n], fault=f"drift-{n}")
        assert err.startswith(b"cmp: EOF on ") and err.count(b"\n") == 1
    print("changed restored, audit and repeat C: 1")
    for fault, shorter in (("check-2.c", b"check-4.c"), ("generator-2.c", b"generator-4.c"),
                           ("step3", b"step4")):
        err = run(install, 1, order, FINAL[:3], fault)
        assert err.startswith(b"cmp: EOF on ") and shorter in err and err.count(b"\n") == 1
        print("changed", fault, "refused at", shorter.decode(), 1)

    for kit, flags in ((old, [ARRAY]), (plain, []), (split, [CHECK]), (plain, [ARRAY, CHECK]),
                       (split, [ARRAY])):
        err = run([*batch, *flags, "--local", "--brief", kit], 1, cc=["single"])
        assert b"differ" in err and b"single" in err and err.count(b"\n") == 1
    print("standalone: 3 wrong array modes and 2 wrong check phases refused after single")
    for name, outputs in (("prefix.h", []), ("check", ["single"])):
        copy = shutil.copytree(split, root / name)
        with (copy / name).open("ab") as f:
            f.write(b"x")
        err = run([*batch, *BATCH, copy], 1, cc=outputs)
        assert err.startswith(b"cmp: EOF on ") and err.count(b"\n") == 1
        print("standalone: changed", name, "refused after", len(outputs), "GCC calls")
    broken = shutil.copytree(split, root / "bad seed")
    executable(broken / "emit", SEED)
    err = run([*batch, *BATCH, broken], 93, order[:1], fault="stop-1")
    assert err == b"stopped 1\n"
    print("standalone: refused after emit returned 93")

    for cmd, seq, outputs in ((install, order, FINAL), (separate, [], ["single", "series"])):
        for i, out in enumerate(outputs, 1):
            err = run(cmd, 23, seq, outputs[:i], "fail-" + out)
            assert err == f"stopped {out}\n".encode()
        err = run(cmd, 1, seq, outputs, "occupied")
        assert (not err if cmd == install else b"File exists" in err)
        assert dest.read_bytes() == b"keep\n"
        dest.rename(root / ("preserved-" + cmd[0]))
        print(cmd[0], "late collision preserved, partial GCC outputs discarded:", *outputs)

    for name in EXTRA:
        (source / name).rename(root / name)
    assert not run(["build_b4.sh", "--seed", issuer, *PROFILE, SERIES], 0, cc=FINAL)
    assert contents(dest) == before[old]
    recovered = dest.rename(root / "old")
    assert not run([*batch, "--local", "--brief", recovered], 0, cc=["single", "series"])
    assert dest.read_bytes() == (old / "check-series").read_bytes()
    dest.rename(root / "old-series")
    print("without array sources: old kit and standalone series recovered", manifest)
    for name in EXTRA:
        (root / name).rename(source / name)
    assert not run(install, 0, order, FINAL)
    assert contents(dest) == before[split]
    recovered = dest.rename(root / "new")
    assert not run([*batch, *BATCH, recovered], 0, cc=["single", "series"])
    assert dest.read_bytes() == (split / "check-series").read_bytes()
    assert before == {kit: contents(kit) for kit in before}
    print("recovered full kit and standalone series", before[split]["SHA256SUMS"][0])
    print("refused", counts.total() - counts[0], "recovered", counts[0], "statuses", sorted(counts.items()))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("a", type=Path)
    parser.add_argument("b", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dual", action="store_true", help="use dual-site manifests")
    group.add_argument("--loan-refs", type=Path, help="use independent post-integration refs.json")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        verify(Path(work), args.a.resolve(strict=True), args.b.resolve(strict=True), args.loan_refs, dual=args.dual)
