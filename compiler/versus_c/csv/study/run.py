"""Paired CSV trials. Only the memcpy control changes generated C."""

import csv
import hashlib
import random
import subprocess as sp
import sys
import tempfile
from pathlib import Path
from statistics import median, quantiles

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import bench

ROUNDS = 31
REPS = 12
MODES = (
    "before",
    "parser",
    "writer",
    "both",
    "nova",
    "c",
    "cpp",
    "rust",
    "goose",
    "skip",
)


def documents():
    yield from bench.documents()
    rng = random.Random(8261)
    words = [
        "Москва",
        "résumé",
        "雨",
        "🌧️",
        "a,b",
        "R&D",
        '"да"',
        "item",
        "17",
        "",
        "\r\n",
    ]
    yield (
        "ragged",
        bench.encode(
            [
                " ".join(rng.choices(words, k=rng.randrange(5)))
                for _ in range(rng.randrange(1, 11))
            ]
            for _ in range(6000)
        ),
    )
    yield (
        "long",
        bench.encode(
            [str(i), "Текст, field 🌿 " * (18 + i % 37) + '"tail"'] for i in range(1152)
        ),
    )
    yield (
        "numbers",
        bench.encode(
            [str(rng.randrange(10**8)) for _ in range(10)] for _ in range(8192)
        ),
    )


def variants(d):
    apps = bench.build(d)
    sp.run(
        [
            "goose",
            "--standalone",
            "--header",
            d / "go.h",
            "-o",
            d / "skip.c",
            HERE / "skip.goose",
        ],
        check=True,
    )
    sp.run(
        [
            "cc",
            "-O3",
            "-march=native",
            "-I",
            d,
            "-DGOOSE",
            "driver.c",
            d / "skip.c",
            "-lm",
            "-ldl",
            "-pthread",
            "-o",
            d / "skip",
        ],
        cwd=bench.HERE,
        check=True,
    )
    apps["skip"] = d / "skip"
    current = bench.SOURCE.read_text()
    old = (
        current[: current.index("fn csv_into(")]
        + (HERE / "before.nova").read_text()
        + "\n"
        + current[current.index("fn parse_csv(") :]
    )
    for m in ("before", "parser", "writer", "both"):
        src = old if m in ("before", "writer") else current
        use_writer = m in ("writer", "both")
        c = bench.Compiler(src, opt_ranges=use_writer)
        code = c.build(True)
        assert ("text_writer" in c.info["csv_into"]) == use_writer
        if use_writer:
            call = "text_copy(w->data + w->used, s.data, s.len);"
            assert code.count(call) == 1
            code = code.replace(
                call, "if (s.len) memcpy(w->data + w->used, s.data, s.len);"
            )
        (d / "generated.h").write_text(code)
        sp.run(
            [
                "cc",
                "-O3",
                "-march=native",
                "-I",
                d,
                "driver.c",
                "bridge.c",
                "-o",
                d / m,
            ],
            cwd=bench.HERE,
            check=True,
        )
        apps[m] = d / m
    return apps


def run(d):
    apps = variants(d)
    bench.verify(apps)
    rng = random.Random(1741)
    with (d / "results.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["kind", "round", "mode", "reps", "total_ns", "peak_kib"])
        for kind, doc in documents():
            data = bench.fixture(doc)
            expected = bench.oracle(doc)
            for mode in MODES:
                if (
                    sp.check_output([apps[mode], "0"], input=data, timeout=10)
                    != expected
                ):
                    raise ValueError((mode, kind))
            for r in range(ROUNDS):
                for m in rng.sample(MODES, len(MODES)):
                    ns, peak = map(
                        int,
                        sp.check_output(
                            [apps[m], str(REPS)], input=data, timeout=30
                        ).split(),
                    )
                    out.writerow([kind, r, m, REPS, ns, peak])
            f.flush()
            print(kind, "done", flush=True)
    (HERE / "results.csv").write_bytes((d / "results.csv").read_bytes())


def report():
    with (HERE / "results.csv").open() as f:
        records = list(csv.DictReader(f))
    assert len(records) == len(MODES) * ROUNDS * 6
    print("median us and peak KiB")
    for kind, doc in documents():
        times = {}
        print(kind, len(doc.encode()), hashlib.sha256(doc.encode()).hexdigest())
        for m in MODES:
            group = [r for r in records if r["kind"] == kind and r["mode"] == m]
            assert [int(r["round"]) for r in group] == list(range(ROUNDS))
            times[m] = [int(r["total_ns"]) / int(r["reps"]) / 1000 for r in group]
            print(
                m, round(median(times[m]), 2), median(int(r["peak_kib"]) for r in group)
            )
        for ref in ("before", "goose", "skip"):
            ratios = [a / b for a, b in zip(times["nova"], times[ref])]
            print(
                ref,
                "paired %",
                *[round((x - 1) * 100, 2) for x in quantiles(ratios, n=4)],
                "wins",
                sum(x < 1 for x in ratios),
            )


if __name__ == "__main__":
    if sys.argv[1:] == ["--run"]:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp))
    report()
