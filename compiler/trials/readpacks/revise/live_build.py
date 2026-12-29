"""Rebuild B4 solutions in the archived workload with another owner GCC kit."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import subprocess as sp
from tempfile import TemporaryDirectory

from live_score import ARCHIVE, HERE, JUDGE, extract, runpacks

MATRIX = HERE.parents[2] / "bootstrap" / "loan-install" / "matrix.json"


def compare(original, installed):
    records = extract(ARCHIVE, saved=json.loads((ARCHIVE / "answers.json").read_text()))
    runpacks.native.checked_kit(original)
    [expected] = [row for row in json.loads(MATRIX.read_text())
                  if row["tag"] == "owner-gcc" and row["options"] == ["--with-series"]]
    for key, name in (("manifest", "SHA256SUMS"), ("emit", "emit")):
        assert sha256((installed / name).read_bytes()).hexdigest() == expected[key]
    for kit in (original, installed):
        sp.run(["sha256sum", "-c", "--quiet", "--strict", "SHA256SUMS"], check=True, cwd=kit)
    for name in ("prefix.h", "c11.sh"):
        assert (original / name).read_bytes() == (installed / name).read_bytes()
    # edit/ also contains a different checksteps.py on the import path.
    modules = run_path(str(HERE / "checksteps.py"))["corpus"](records)
    for text in modules:
        a, b = [JUDGE.generate(kit, "b4", text) for kit in (original, installed)]
        assert a and a == b
    print(len(modules), "modules, equal C", flush=True)
    native = runpacks.native
    archives = [{r["name"]: r for r in native.read(HERE / s / "builds.csv")}
                for s in native.SERIES]
    count = 0
    with TemporaryDirectory() as tmp:
        for key, sources in runpacks.matrix(HERE / "programs.json").items():
            if key[0] != "b4":
                continue
            name = native.name(key)
            row = native.build(installed, Path(tmp) / name, key, sources, False)
            for archive in archives:
                for field in ("source", "size", "binary"):
                    assert str(row[field]) == archive[name][field], (name, field)
            count += 1
    print(count, "packages, matching hashes in both series")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("original", type=Path)
    p.add_argument("installed", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    compare(args.original.resolve(), args.installed.resolve())
