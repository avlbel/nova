"""One executable, identical reservations and loop, varying only the starting offsets."""

import csv
import os
import random
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from bench import HERE, expected
from layout import variant

STRIDES = (0, 4, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096)


def measure(d, path):
    code = variant("twenty", "aligned")
    assert code.count("+512,") == code.count("+ 0*i;") == 1
    code = code.replace("+512,", "+20480,").replace(
        "s->data = (int32_t*)s->data + 0*i;",
        """
    size_t stride = strtoul(getenv("STRIDE"),NULL,10);
    if(stride>4096 || stride%4!=0 || i>20) abort();
    s->data = (int32_t*)s->data + (stride/4)*i;""",
    )
    (d / "generated.h").write_text(code)
    sp.run(
        [
            "cc",
            "-O3",
            "-march=native",
            "-I",
            d,
            "../chains/driver.c",
            "bridge.c",
            "-o",
            d / "run",
        ],
        cwd=HERE,
        check=True,
    )
    rng = random.Random(4379)
    xs = [rng.randrange(-128, 128) for _ in range(128)]
    cases = [(stride, n) for stride in STRIDES for n in (13, 128)]
    with path.open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            ["n", "stride", "round", "reps", "ns", "hwm_kib", "vm_kib", "result"]
        )
        for r in range(21):
            rng.shuffle(cases)
            for stride, n in cases:
                reps = 4000 if n == 13 else 500
                data = struct.pack(f"<{n}i", *xs[:n])
                ns, rss, vm, value = map(
                    int,
                    sp.check_output(
                        [d / "run", str(n), str(reps), "0"],
                        input=data,
                        env={**os.environ, "STRIDE": str(stride)},
                    ).split(),
                )
                assert value == expected("twenty", xs[:n])
                w.writerow([n, stride, r, reps, ns, rss, vm, value])


if __name__ == "__main__":
    path = HERE / "stride.csv"
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            measure(Path(tmp), path)
    data = {}
    with path.open() as f:
        for row in csv.DictReader(f):
            data.setdefault((int(row["stride"]), int(row["n"])), []).append(
                int(row["ns"]) / int(row["reps"])
            )
    for s in STRIDES:
        print(s, *[round(statistics.median(data[s, n]), 2) for n in (13, 128)])
