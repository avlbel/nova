"""Приёмка архивной установки B4. Нужны доверенные base-clang и четыре комплекта с серией."""
from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess as sp
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from check_split_verify import NORMAL, TEXTS, refusal
from column_install import LIMIT, TOO_LARGE, controls
from native_series_check import isolated
from series_install import HERE, TAGS, TOOLS, contents, digest

PROGRAMS = ("versus_c/integration/sensor.nova", "versus_c/stream/work.nova")
PHASES = ["--split-steps", "--pack-columns"]
B = "--split-check"
SERIES = "--with-series"


def extract(revision, dest, patterns):
    zipdata = sp.check_output(["git", "archive", "--format=zip", revision,
                               *[":(glob)compiler/" + p for p in patterns]], cwd=HERE.parents[1])
    with ZipFile(BytesIO(zipdata)) as archive:
        archive.extractall(dest)


def references(kits):
    """Составить эталоны заранее, вне дерева установки."""
    runs = [json.loads((HERE / "check-split-cost" / run / "manifest.json").read_text())["builds"]
            for run in ("first", "repeat")]
    refs = {}
    for tag in TAGS:
        for variant, series in (("a", True), ("b", True), ("b", False)):
            manifest, access = controls(kits, *tag.split("-"), split=True, series=series)
            for run in runs:
                row = run[tag][variant]
                assert row["kit_sha256"] == digest(kits / tag / "SHA256SUMS")
                expected = manifest
                for name in ("check", "check-series") if series else ("check",):
                    old = (run[tag]["a"][name][1] + "  " + name + "\n").encode()
                    new = (row[name][1] + "  " + name + "\n").encode()
                    assert expected.count(old) == 1
                    expected = expected.replace(old, new)
                key = tag, variant, series
                assert refs.setdefault(key, (expected, access)) == (expected, access)
    return refs


def run(root, env, *cmd, raw=None, output=sp.PIPE):
    p = sp.run(cmd, cwd=root, env=env, input=raw, stdout=output, stderr=sp.PIPE, timeout=420)
    return p.returncode, p.stdout, p.stderr


def snapshot(folder, env):
    assert not folder.is_symlink()
    files = list(folder.iterdir())
    assert all(f.is_file() and not f.is_symlink() for f in files)
    got = run(folder, env, "sha256sum", "--strict", "-c", "--quiet", "SHA256SUMS")
    assert got == (0, b"", b""), got
    return {f.name: (stat.S_IMODE(f.stat().st_mode), f.read_bytes()) for f in files}


def examples(root, compiler):
    cases = {compiler / p: b"" for p in PROGRAMS}
    samples = [*TEXTS, *(TEXTS[-1].ljust(n) for n in range(LIMIT - 1, LIMIT + 2))]
    for i, (raw, err) in enumerate(zip(samples, (*NORMAL, b"", b"", TOO_LARGE), strict=True)):
        path = root / rf"input \test {i}"
        path.write_bytes(raw)
        cases[path] = err
    return cases


def oracle(root, env, ordinary, cases):
    expected = {}
    for path, err in cases.items():
        raw = path.read_bytes()
        single = run(root, env, ordinary / "check", raw=raw)
        assert single == (2 if err else 0, b"", err), (path, single)
        code, body, diag = run(root, env, ordinary / "emit", "--diagnostics=json", raw=raw)
        assert (code, diag) == (single[0], err) and bool(body) == (code == 0)
        source = (ordinary / "prefix.h").read_bytes() + body if not code else b""
        expected[path] = single, (code, source, diag)
    return expected


def applications(root, env, kit, expected):
    for path, (single, output) in expected.items():
        raw = path.read_bytes()
        assert run(root, env, kit / "check", raw=raw) == single, (kit, path)
        got = run(root, env, "bash", kit / "c11.sh", "--diagnostics=json", raw=raw)
        assert got == output, (kit, path, got[0], got[2])
    app = kit / "check-series"
    if not app.exists():
        return  # Состав комплекта уже сверен по манифесту.
    paths = list(expected) * 2
    assert len(paths) == 16
    for n in range(1, 17):
        lines = b"".join(expected[p][0][2] or b"0\n" for p in paths[:n])
        got = run(root, env, app, *paths[:n])
        assert got == (0, lines, b""), (kit, n, got)
    for n in (0, 17):
        got = run(root, env, app, *([paths[0]] * n))
        assert got == (2, b"", refusal("B4_INPUT", "arguments", False)), got
    got = run(root, env, app, paths[0], root / "missing", paths[1])
    assert got == (1, b"0\n1\n0\n", b""), got
    with open("/dev/full", "wb") as full:
        for path in (paths[0], paths[2]):
            assert run(root, env, app, path, output=full) == (1, None, b"")


def verify(root, kits, revision):
    revision = sp.check_output(["git", "rev-parse", "--verify", "--end-of-options",
                                revision + "^{commit}"], cwd=HERE, text=True).strip()
    source = root / "archive"
    patterns = ["bootstrap/*." + ext for ext in ("nova", "sh", "h", "c")]
    extract(revision, source, [*patterns, "runtime01.h", *PROGRAMS])
    compiler = source.rename(root / r"moved \tree") / "compiler"
    native = compiler / "bootstrap"
    print("Архив", revision, "файлов bootstrap", len(list(native.iterdir())), flush=True)
    tools = root / "tools"
    tools.mkdir()
    for name in TOOLS.split():
        (tools / name).symlink_to(shutil.which(name))
    env = dict(PATH=str(tools), LC_ALL="C")
    separate = isolated(root / "series-tools")  # Отдельный сборщик публикует через ln.
    for restricted in (env, separate):
        assert not any(shutil.which(x, path=restricted["PATH"]) for x in ("git", "python", "python3"))
    refs = references(kits)
    base = kits / "base-clang"
    contents(base)
    cases = examples(root, compiler)
    results = {tag: oracle(root, env, kits / tag, cases) for tag in TAGS}
    stage = root / r"new \target"
    stage.mkdir()
    dest = stage / "kit"
    moved = root / r"installed \kits"
    moved.mkdir()

    def install(tag, label, seed, variant="b", series=True):
        profile, cc = tag.split("-")
        opts = ["--profile", profile, "--cc", cc, *PHASES]
        if variant == "b":
            opts.append(B)
        if series:
            opts.append(SERIES)
        if seed:
            got = run(root, env, "bash", native / "build_b4.sh", *opts, "--seed", seed, dest)
        else:
            got = run(root, env, "bash", native / "build_b4.sh", *opts, dest)
            assert got[:2] == (127, b"") and b"python3: command not found" in got[2], got
            assert not list(stage.iterdir())
            python = dict(PATH=os.environ["PATH"], LC_ALL="C", PYTHONDONTWRITEBYTECODE="1")
            got = run(root, python, "bash", full / "build_b4.sh", *opts, dest)
        assert got == (0, b"", b""), (tag, label, got)
        manifest, access = refs[tag, variant, series]
        before = snapshot(dest, env)
        assert before["SHA256SUMS"][1] == manifest
        assert {k: os.access(dest / k, os.X_OK) for k in before} == access
        kit = dest.rename(moved / (tag + " " + label))
        assert not list(stage.iterdir())
        assert snapshot(kit, env) == before
        applications(root, env, kit, results[tag])
        if label in ("first", "rollback"):
            opts = [B] if variant == "b" else []
            got = run(root, separate, "bash", native / "build_series_check.sh", *opts,
                      "--local", "--brief", "--cc", cc, kit, dest)
            assert got == (0, b"", b"") and dest.read_bytes() == before["check-series"][1], got
            dest.unlink()
            assert not list(stage.iterdir())
        print(tag, label, digest(kit / "SHA256SUMS"), flush=True)
        return kit

    first = {}
    seed = Path(shutil.copy(base / "emit", root / r"base \clang"))
    for cc in ("gcc", "clang"):
        tag = "counter-" + cc
        first[tag] = install(tag, "first", seed)
        seed = first[tag] / "emit"
    last = install("counter-gcc", "last", seed)
    assert snapshot(first["counter-gcc"], env) == snapshot(last, env)
    for tag in TAGS:
        if tag not in first:
            seed = Path(shutil.copy(kits / tag / "emit", root / tag))
            first[tag] = install(tag, "first", seed)
        seed = first[tag] / "emit"
        repeat = install(tag, "repeat", seed)
        assert snapshot(first[tag], env) == snapshot(repeat, env)
        install(tag, "without-series", seed, series=False)
        install(tag, "rollback", seed, variant="a")
    # Начальный путь Python дополнительно требует модулей компилятора и его заголовков.
    tree = root / r"from \python"
    shutil.copytree(compiler, tree / "compiler")
    extract(revision, tree, ["bootstrap/*.py", "*01.py", "*01/*.py", "*01.h"])
    full = tree / "compiler/bootstrap"
    for tag in ("owner-gcc", "counter-clang"):
        kit = install(tag, "python", None)
        assert snapshot(kit, env) == snapshot(first[tag], env)
    assert references(kits) == refs
    print("Проверены перенос, смена компилятора, возврат к A, отдельная серия и запуск без seed")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kits", type=Path)
    parser.add_argument("--revision", default="HEAD")
    if not __debug__:
        parser.error("keep assertions")
    args = parser.parse_args()
    with TemporaryDirectory() as work:
        verify(Path(work).resolve(), args.kits.resolve(strict=True), args.revision)
