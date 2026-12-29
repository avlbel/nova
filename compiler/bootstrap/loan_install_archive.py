"""Приёмка B4 из git archive после переноса выбора координат B4_BORROW.

Две цепочки от Python, затем только от полученного emit. Для каждого
профиля и компилятора C сверяются обе конфигурации методов в обычном
режиме и с тремя флагами фаз и упаковки. Итого 16 установок с серией,
два повтора и две установки без неё. Шесть отдельных сборок check-series.

Эталоны trial/B и trial/B-plain получены независимо через A. Проверить
их по refs.json и обычные комплекты по loan-action/kits.json из архива.
Выполнять проверки новых координат только на сверенных комплектах B.
Кроме восьми входов array_install_archive проверить шесть исправленных
позиций на каждый поддержанный метод, включая вложенные конфликты.
"""
from argparse import ArgumentParser
from dataclasses import replace
from itertools import product
import json
from pathlib import Path
import shutil
import stat
import subprocess as sp
from tempfile import TemporaryDirectory

from array_front import examples, expected
from array_install_archive import PHASES, PROGRAMS, SHRINK, environments, inputs, without_series
from check_install_archive import applications, extract, oracle, run, snapshot
from loan_kits import manifest
from native_time import stamp
from series_install import HERE, TAGS, digest

PLAIN, SHRUNK = "B-plain", "B"
ORDINARY, SPLIT = "e0c0p0", "e1c1p1"


def references(env, trial, data):
    rows = json.loads((data / "loan-action/kits.json").read_text())
    matrix = json.loads((trial / "refs.json").read_text())
    assert len(rows) == 8 and set(matrix) == {PLAIN, SHRUNK}
    refs = {}
    for tag, side in product(TAGS, (PLAIN, SHRUNK)):
        row, = [r for r in rows if r["tag"] == tag and r["shrink"] is (side == SHRUNK)]
        for key in (ORDINARY, SPLIT):
            folder = trial / side / (tag if key == ORDINARY else tag + "-" + key)
            hashes = manifest(folder)
            if key == ORDINARY:
                assert hashes == row["b"] and hashes != row["a"], (tag, side)
            files = snapshot(folder, env)
            for name, (mode, raw) in files.items():
                assert stamp(raw) == matrix[side][tag][key][name], (tag, side, key, name)
                if key == SPLIT:
                    original = refs[tag, side, ORDINARY][name]
                    assert mode == original[0]
                    if name in ("prefix.h", "c11.sh"):
                        assert raw == original[1]
            refs[tag, side, key] = files
    return refs


def groups(root, source, data, costs):
    base = inputs(root, source, data, costs)
    result = {PLAIN: [base["A"]], SHRUNK: [base["B"]]}
    # applications ожидает два успеха и первый отказ в начале каждой восьмёрки.
    good = dict(list(base["A"].items())[:2])
    assert list(good.values()) == [b"", b""]
    for method in ("push", "remove", "truncate"):
        cases = good.copy()
        for case in examples(method):
            if case.group not in ("base-site", "index-site", "push-site"):
                continue
            raw, before, after, _ = expected(case)
            same, plain, fixed, _ = expected(replace(case, marked=case.marked.replace("~", "")))
            assert raw == same and after != fixed and json.loads(fixed)["code"] == "B4_BORROW"
            if method == "push":
                assert before == after and plain == fixed
            path = root / rf"loan \{method} {len(cases)}.nova"
            path.write_bytes(raw)
            cases[path] = fixed
        assert len(cases) == 8
        result[SHRUNK].append(cases)
        if method == "push":
            result[PLAIN].append(cases)
    return result


def verify(root, trial, revision):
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
    extract(revision, root / "records", ["bootstrap/loan-action/kits.json",
            "bootstrap/array-change/project.txt", "bootstrap/array-cost/*/manifest.json"])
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
    refs = references(env, trial, data)
    cases = groups(root, source, data, costs)
    replies = {}
    for tag, side in product(TAGS, cases):
        batches = [oracle(root, env, trial / side / tag, batch) for batch in cases[side]]
        replies[tag, side] = batches
        if side == SHRUNK:
            for name in PROGRAMS:
                path = source / "compiler" / name
                body = batches[0][path][1][1].removeprefix(refs[tag, side, ORDINARY]["prefix.h"][1])
                assert stamp(body) == costs["stdout"][f"{tag.split('-')[0]} emit {path.stem}"]
    installed = {}
    covered = set()

    def install(tag, label, seed, side, key, *, series=True):
        profile, cc = tag.split("-")
        opts = ["--profile", profile, "--cc", cc]
        if side == SHRUNK:
            opts.append(SHRINK)
        if key == SPLIT:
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
            assert seed.parent in installed
            got = run(root, env, "bash", native / "build_b4.sh", *opts, "--seed", seed, dest)
            assert got == (0, b"", b""), (tag, label, got)
        original = refs[tag, side, key]
        target = original if series else without_series(original)
        assert snapshot(dest, env) == target, (tag, label)
        kit = dest.rename(moved / (tag + " " + label))
        assert not list(stage.iterdir()) and snapshot(kit, env) == target
        installed[kit] = target
        if series:
            covered.add((tag, side, key))
        for batch, expected_batch in zip(cases[side], replies[tag, side], strict=True):
            assert oracle(root, env, kit, batch) == expected_batch
            applications(root, env, kit, expected_batch)
        if label in ("python", "rollback", "without-series"):
            flags = [opt for opt in (SHRINK, "--split-check") if opt in opts]
            got = run(root, env, "bash", native / "build_series_check.sh", *flags,
                      "--local", "--brief", "--cc", cc, kit, dest)
            assert got == (0, b"", b"") and not dest.is_symlink(), got
            assert (stat.S_IMODE(dest.stat().st_mode), dest.read_bytes()) == original["check-series"]
            for batch in cases[side]:
                lines = b"".join(err or b"0\n" for err in batch.values())
                assert run(root, env, dest, *batch) == (0, lines, b"")
            dest.unlink()
            assert not list(stage.iterdir())
        print(tag, label, side, key, digest(kit / "SHA256SUMS"), flush=True)
        return kit / "emit"

    for tag, other in (("owner-gcc", "owner-clang"), ("counter-clang", "counter-gcc")):
        seed = install(tag, "python", None, SHRUNK, SPLIT)
        seed = install(other, "switch", seed, SHRUNK, ORDINARY)
        seed = install(other, "rollback", seed, PLAIN, ORDINARY)
        seed = install(other, "without-series", seed, SHRUNK, ORDINARY, series=False)
        seed = install(tag, "repeat", seed, SHRUNK, SPLIT)
        seed = install(tag, "split-plain", seed, PLAIN, SPLIT)
        seed = install(other, "split-plain", seed, PLAIN, SPLIT)
        seed = install(other, "split-shrink", seed, SHRUNK, SPLIT)
        seed = install(tag, "plain", seed, PLAIN, ORDINARY)
        install(tag, "shrink", seed, SHRUNK, ORDINARY)
    assert len(installed) == 20 and set(moved.iterdir()) == installed.keys()
    assert len(covered) == 16 and covered == refs.keys()
    for kit, files in installed.items():
        assert snapshot(kit, env) == files, kit
    assert references(env, trial, data) == refs
    assert not list(Path(env["TMPDIR"]).iterdir())
    print("20 установок, 2 запуска с Python, 18 от emit B, 6 отдельных сборок check-series")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path, help="каталог B, B-plain и refs.json с эталонами от A")
    parser.add_argument("--revision", required=True, help="ревизия установщика для git archive")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        verify(Path(work).resolve(), args.trial.resolve(strict=True), args.revision)
