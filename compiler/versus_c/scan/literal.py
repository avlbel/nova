"""Follow-up trial for the fixed four-byte literal, separate from the main run."""

import csv
import random
import statistics
import subprocess as sp
import tempfile
from pathlib import Path

import run

MODES = ("nova", "scans", "c", "cpp", "rust", "goose", "literal")


def documents():
    for name, op, data in run.cases():
        if op == 2:
            yield name, data
    rng = random.Random(4373)
    yield "search_random", rng.randbytes(840000).hex().upper().encode()[:840000]
    yield "search_all", b"ERR " * 210000


def measure(d):
    apps = run.build(d)
    apps["literal"] = d / "literal"
    sp.run(
        ["cc", "-O3", "-march=native", "driver.c", "literal.c", "-o", apps["literal"]],
        check=True,
        cwd=run.HERE,
    )
    rng = random.Random(4813)
    for i in range(100):
        sample = b"x" * i + b"ERR ERR E" + b"x" * (99 - i)
        assert run.invoke(apps["literal"], 2, sample) == (2).to_bytes(8, "little")
    with (d / "literal.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["case", "round", "mode", "reps", "total_ns", "peak_kib"])
        for name, data in documents():
            expected = data.count(b"ERR ")
            for m in MODES:
                assert run.invoke(apps[m], 2, data) == expected.to_bytes(8, "little")
            for r in range(run.ROUNDS):
                for m in rng.sample(MODES, len(MODES)):
                    ns, kb, count = map(
                        int, run.invoke(apps[m], 2, data, run.REPS).split()
                    )
                    assert count == expected
                    out.writerow([name, r, m, run.REPS, ns, kb])
    (run.HERE / "literal.csv").write_bytes((d / "literal.csv").read_bytes())


def report():
    rows = list(csv.DictReader((run.HERE / "literal.csv").read_text().splitlines()))
    print(*MODES)
    for name, _ in documents():
        times = {}
        for m in MODES:
            times[m] = [
                int(r["total_ns"]) / int(r["reps"]) / 1000
                for r in rows
                if r["case"] == name and r["mode"] == m
            ]
            assert len(times[m]) == run.ROUNDS
        print(name, *[round(statistics.median(t), 1) for t in times.values()])


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["--run"]:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp))
    report()
