"""Re-run the previous whole-CSV baselines separately for the hourly report."""

import csv
import random
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "flights"))
from run import build, documents

OUTPUT = HERE / "references.csv"
MODES = ("c", "cpp", "rust", "goose", "auto")


def run(d, path):
    documents(d, path)
    build(d)
    rng = random.Random(5513)
    jobs = list(range(1, 13))
    modes = list(MODES)
    with (d / OUTPUT.name).open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["mode", "month", "round", "reps", "ns", "hwm_kib"])
        for r in range(15):
            rng.shuffle(jobs)
            for m in jobs:
                rng.shuffle(modes)
                for mode in modes:
                    lines = sp.check_output(
                        [d / mode, d / str(m)], text=True
                    ).splitlines()
                    stage, reps, ns, kb = map(int, lines[1].split())
                    assert stage == 1
                    w.writerow([mode, m, r, reps, ns, kb])
            out.flush()
    OUTPUT.write_bytes((d / OUTPUT.name).read_bytes())


if __name__ == "__main__":
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp), Path(sys.argv[sys.argv.index("--run") + 1]))
    with OUTPUT.open() as f:
        rows = list(csv.DictReader(f))
    for mode in MODES:
        times = [
            sum(
                int(x["ns"]) / int(x["reps"]) / 1e6
                for x in rows
                if x["mode"] == mode and int(x["round"]) == r
            )
            for r in range(15)
        ]
        print(mode, round(statistics.median(times), 2), "ms/year")
