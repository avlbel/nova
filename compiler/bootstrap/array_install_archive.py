"""Проверка --array-shrink из git archive. Нужны доверенные A и матрица B из array_build.py."""
from argparse import ArgumentParser
import json
from pathlib import Path
import shutil
import stat
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from array_front import Case, expected
from check_install_archive import applications, extract, oracle, run, snapshot
from native_time import stamp
from series_install import HERE, TAGS, TOOLS, digest

PROGRAMS = ("examples/v01/scores.nova", "versus_c/llvm01/stack_loop.nova",
            "versus_c/llvm01/owner.nova", "versus_c/llvm01/resize.nova")
PHASES = ("--split-steps", "--split-check", "--pack-columns")
SHRINK = "--array-shrink"
# Единственный вызов Python допускается внутри вложенной сборки base.
PROBE = r"""#!/usr/bin/env bash
set -eu
[[ $# == 6 && $1 == -S && $2 == arithmetic_host.py && $4 == --cc && $6 == --places ]]
[[ $3 == "$PARENT"/.nova-b4.*/.nova-b4.*/step1 && ! -e "$PARENT/kit" ]]
printf '%s\n' "$5" >> "$LOG"
exec "$PYTHON" "$@"
"""


def environments(root, stage):
    tools = root / "tools"
    tools.mkdir()
    for name in [*TOOLS.split(), "ln"]:
        (tools / name).symlink_to(shutil.which(name))
    scratch = root / "tmp"
    scratch.mkdir()
    native = dict(PATH=str(tools), LC_ALL="C", TMPDIR=str(scratch))
    probe = root / "with python"
    probe.mkdir()
    command = probe / "python3"
    command.write_text(PROBE)
    command.chmod(0o700)
    python = dict(native, PATH=f"{probe}:{tools}", PYTHONDONTWRITEBYTECODE="1",
                  PYTHON=sys.executable, LOG=str(root / "trace"), PARENT=str(stage))
    assert not any(shutil.which(x, path=native["PATH"]) for x in ("git", "python3", "python"))
    assert not shutil.which("git", path=python["PATH"])
    return native, python


def inputs(root, source, data, costs):
    # Первые два успеха и первый отказ нужны для проверок чтения и записи в applications.
    rows = [(b"fn f(x:&mut Array<usize>){x.push(0)}\n", b"", b""),
            (b"fn f()->usize{return 42}\n", b"", b"")]
    for case in (Case("borrow", "fn n(x:&mut Array<usize>)->usize{return x.len}\n"
                      "fn test(x:&mut Array<usize>){x.remove(n(@&mut x))}\n", "E_BORROW", "overlap"),
                 Case("type", "fn test(x:&mut Array<usize>){x.truncate(@true)}\n",
                      "E_TYPE", "type_mismatch")):
        rows.append(expected(case)[:3])
    cases = {"A": {}, "B": {}}
    for i, (raw, a, b) in enumerate(rows):
        path = root / rf"input \case {i}.nova"
        path.write_bytes(raw)
        cases["A"][path], cases["B"][path] = a, b
    deltas = (data / "array-change/project.txt").read_text().splitlines()
    for name in PROGRAMS:
        path = source / "compiler" / name
        row, = [line.split() for line in deltas if line.startswith(f"delta project compiler/{name} ")]
        assert row[4] == row[6] == "ok" and row[5] != "ok"
        info = stamp(path.read_bytes())
        assert info == costs["inputs"][path.stem] and row[3] == info[1]
        cases["A"][path], cases["B"][path] = row[5].encode() + b"\n", b""
    return cases


def references(env, old, new, data, costs):
    matrix = json.loads((data / "array-change/matrix.json").read_text())
    refs = {}
    commands = {"emit", "check", "check-series"}
    for tag in TAGS:
        for side, split in (("A", False), ("B", False), ("B", True)):
            key = "e1c1p1" if split else "e0c0p0"
            kit = (old if side == "A" else new) / (f"{tag}-{key}" if split else tag)
            if not split:
                assert digest(kit / "SHA256SUMS") == costs["builds"]["kits"][tag][side]
            files = snapshot(kit, env)
            assert set(files) == commands | {"SHA256SUMS", "prefix.h", "c11.sh"}
            assert {k for k, (mode, _) in files.items() if mode & 0o111} == commands
            for name, (mode, raw) in files.items():
                if name in costs["builds"]["common"]:
                    assert stamp(raw)[1] == costs["builds"]["common"][name]
                if side == "B":
                    assert stamp(raw) == matrix[tag][key][name], (tag, key, name)
                    assert mode == refs[tag, "A", False][name][0], (tag, key, name)
            refs[tag, side, split] = files
    return refs


def without_series(files):
    result = files.copy()
    _, command = result.pop("check-series")
    mode, raw = result["SHA256SUMS"]
    line = (stamp(command)[1] + "  check-series\n").encode()
    assert raw.endswith(line) and raw.count(line) == 1
    result["SHA256SUMS"] = mode, raw.removesuffix(line)
    return result


def verify(root, old, new, revision):
    revision = sp.check_output(["git", "rev-parse", "--verify", "--end-of-options",
                                revision + "^{commit}"], cwd=HERE, text=True).strip()
    print("Архив", revision, flush=True)
    source = root / "archive"
    patterns = ["bootstrap/*." + ext for ext in ("nova", "sh", "h", "c")]
    extract(revision, source, [*patterns, "runtime01.h", *PROGRAMS])
    source = source.rename(root / r"moved \tree")
    native = source / "compiler/bootstrap"
    tree = root / r"from \python"
    shutil.copytree(source, tree)
    extract(revision, tree, ["bootstrap/*.py", "*01.py", "*01/*.py", "*01.h"])
    full = tree / "compiler/bootstrap"
    extract(revision, root / "records", [
        "bootstrap/array-change/project.txt", "bootstrap/array-change/matrix.json",
        "bootstrap/array-cost/*/manifest.json",
    ])
    data = root / "records/compiler/bootstrap"
    costs, repeat = [json.loads((data / "array-cost" / run_id / "manifest.json").read_text())
                     for run_id in ("first", "repeat")]
    assert all(costs[k] == repeat[k] for k in ("builds", "inputs", "stdout"))
    stage = root / r"new \target"
    stage.mkdir()
    dest = stage / "kit"
    moved = root / r"installed \kits"
    moved.mkdir()
    env, python = environments(root, stage)
    refs = references(env, old, new, data, costs)
    cases = inputs(root, source, data, costs)
    replies = {}
    for tag in TAGS:
        for side, base in (("A", old), ("B", new)):
            replies[tag, side] = oracle(root, env, base / tag, cases[side])
        for path, pair in replies[tag, "B"].items():
            if path.parent == root:
                continue
            body = pair[1][1].removeprefix(refs[tag, "B", False]["prefix.h"][1])
            assert stamp(body) == costs["stdout"][f"{tag.split('-')[0]} emit {path.stem}"]
    installed = {}
    private = root / r"private \tree"
    assert run(root, env, "bash", native / "stage_array.sh", private) == (0, b"", b"")

    def install(tag, label, seed, side="B", split=False, series=True, legacy=False):
        profile, cc = tag.split("-")
        opts = ["--profile", profile, "--cc", cc]
        if side == "B" and not legacy:
            opts.append(SHRINK)
        if split:
            opts.extend(PHASES)
        if series:
            opts.append("--with-series")
        if seed is None:
            got = run(root, env, "bash", native / "build_b4.sh", *opts, dest)
            assert got[:2] == (127, b"") and b"python3: command not found" in got[2], got
            assert not list(stage.iterdir())
            got = run(root, python, "bash", full / "build_b4.sh", *opts, dest)
            assert got == (0, b"", b""), (tag, got)
            log = Path(python["LOG"])
            assert log.read_text() == cc + "\n"
            log.unlink()
        else:
            builder = private / "bootstrap" if legacy else native
            got = run(root, env, "bash", builder / "build_b4.sh", *opts, "--seed", seed, dest)
            assert got == (0, b"", b""), (tag, label, got)
        original = refs[tag, side, split]
        target = original if series else without_series(original)
        assert snapshot(dest, env) == target, (tag, label)
        kit = dest.rename(moved / (tag + " " + label))
        assert not list(stage.iterdir()) and snapshot(kit, env) == target
        installed[kit] = target
        assert oracle(root, env, kit, cases[side]) == replies[tag, side]
        applications(root, env, kit, replies[tag, side])
        if label in ("python", "rollback", "without-series"):
            flags = [opt for opt in (SHRINK, "--split-check") if opt in opts]
            got = run(root, env, "bash", native / "build_series_check.sh", *flags,
                      "--local", "--brief", "--cc", cc, kit, dest)
            assert got == (0, b"", b"") and not dest.is_symlink(), got
            assert (stat.S_IMODE(dest.stat().st_mode), dest.read_bytes()) == original["check-series"]
            lines = b"".join(err or b"0\n" for err in cases[side].values())
            assert run(root, env, dest, *cases[side]) == (0, lines, b"")
            dest.unlink()
            assert not list(stage.iterdir())
        print(tag, label, side, "e1c1p1" if split else "e0c0p0", digest(kit / "SHA256SUMS"), flush=True)
        return kit / "emit"

    # При возврате к A меняется только --array-shrink. Входом остаётся emit расширенного B.
    for tag, other in (("owner-gcc", "owner-clang"), ("counter-clang", "counter-gcc")):
        first = install(tag, "python", None, split=True)
        second = install(other, "switch", first)
        rollback = install(other, "rollback", second, side="A")
        again = install(other, "without-series", rollback, series=False)
        install(tag, "repeat", again, split=True)
        install(tag, "private", old / tag / "emit", split=True, legacy=True)
    assert len(installed) == 12 and set(moved.iterdir()) == installed.keys()
    for kit, files in installed.items():
        assert snapshot(kit, env) == files, kit
    assert references(env, old, new, data, costs) == refs
    assert not list(Path(env["TMPDIR"]).iterdir())
    print("12 установок, 2 запуска с Python, 10 от emit, 6 отдельных сборок check-series")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path, help="четыре комплекта A с --with-series")
    parser.add_argument("new", type=Path, help="комплекты B из array_build.py, включая *-e1c1p1")
    parser.add_argument("--revision", required=True, help="ревизия установщика для git archive")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        verify(Path(work).resolve(), args.old.resolve(strict=True), args.new.resolve(strict=True),
               args.revision)
