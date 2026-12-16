"""Decode raw UTF-8 CSV into the same owned bytes, u32 cuts and u64 row ends."""

import argparse
import csv
import hashlib
import io
import os
import random
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from nova01 import Compiler

SOURCE = HERE.parents[1] / "examples/v01/csv.nova"
MODES = ("nova", "c", "cpp", "rust", "goose")
ROUNDS = 21
REPS = 10


def build(d, sanitize=False, nova_only=False):
    flags = ["-O3", "-march=native"]
    if sanitize:
        flags = [
            "-O2",
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            "-no-pie",
        ]
    cc = ["cc", *flags, "-I", d, "driver.c"]
    compiler = Compiler(SOURCE.read_text(), opt_ranges=True)
    (d / "generated.h").write_text(compiler.build(library=True))
    sp.run([*cc, "bridge.c", "-o", d / "nova"], check=True, cwd=HERE)
    if nova_only or sanitize:
        return {"nova": d / "nova"}
    sp.run([*cc, "scan.c", "-o", d / "c"], check=True, cwd=HERE)
    sp.run(
        ["g++", *flags, "-std=c++17", "-x", "c++", "-c", "scan.c", "-o", d / "cpp.o"],
        check=True,
        cwd=HERE,
    )
    sp.run([*cc, d / "cpp.o", "-lstdc++", "-o", d / "cpp"], check=True, cwd=HERE)
    sp.run(
        [
            "rustc",
            "--edition=2021",
            "-Copt-level=3",
            "-Ctarget-cpu=native",
            "--crate-type=staticlib",
            "parse.rs",
            "-o",
            d / "rust.a",
        ],
        check=True,
        cwd=HERE,
    )
    sp.run(
        [*cc, d / "rust.a", "-lm", "-ldl", "-lpthread", "-o", d / "rust"],
        check=True,
        cwd=HERE,
    )
    sp.run(
        [
            "goose",
            "--standalone",
            "--header",
            d / "go.h",
            "-o",
            d / "go.c",
            "parse.goose",
        ],
        check=True,
        cwd=HERE,
    )
    sp.run(
        [*cc, "-DGOOSE", d / "go.c", "-lm", "-ldl", "-pthread", "-o", d / "goose"],
        check=True,
        cwd=HERE,
    )
    return {m: d / m for m in MODES}


def encode(rows):
    s = io.StringIO(newline="")
    csv.writer(s).writerows(rows)
    return s.getvalue()


def documents():
    parts = ["Москва", "μs", "🌿", "naïve", "e\u0301", "大阪", "δ", "ok"]
    yield (
        "plain",
        encode(
            [str(i), parts[i % 8], str(i * 3), "", "yes", "x" * (i % 47)]
            for i in range(16384)
        ),
    )
    # Same input as the parsed-cell experiment in ../text.
    yield (
        "mixed",
        encode(
            [
                str(i),
                parts[i % 8],
                "x,y",
                f'line\n"{i}"',
                "" if i % 2 else "z" * 11,
                "a" * (i % 160),
            ]
            for i in range(4096)
        ),
    )
    yield (
        "quoted",
        encode(
            [str(i), 'a,"b"\r\n' * (i % 7 + 1), f'"{parts[i % 8]}"', '"' * 8]
            for i in range(8192)
        ),
    )


def oracle(doc):
    payload = bytearray()
    cuts = [0]
    ends = []
    for row in csv.reader(io.StringIO(doc, newline=""), strict=True):
        for cell in row:
            payload.extend(cell.encode("utf8"))
            cuts.append(len(payload))
        ends.append(len(cuts) - 1)
    return (
        struct.pack("<QQQ", len(payload), len(cuts), len(ends))
        + payload
        + struct.pack(f"<{len(cuts)}I", *cuts)
        + struct.pack(f"<{len(ends)}Q", *ends)
    )


def fixture(doc):
    data = doc.encode("utf8")
    return struct.pack("<I", len(data)) + data


def cases():
    for text in [
        "",
        "\r\n",
        "\n\n",
        ",",
        "x,",
        '""',
        '""""',
        '"",,',
        "x\r\ny\rz",
        'x,"a\r\nb","c""d"',
        "🪐,e\u0301,\0",
        "a,b\nc\n\n,",
    ]:
        yield text, True
    rng = random.Random(376)
    for _ in range(64):
        rows = [
            [
                "".join(rng.choices('aя猫🌿"\r\n,\0 ', k=rng.randrange(16)))
                for _ in range(rng.randrange(9))
            ]
            for _ in range(rng.randrange(1, 12))
        ]
        yield encode(rows), True
    # Deliberately stricter than Python on quotes inside an unquoted field.
    for bad in [
        'a"b',
        '"abc',
        'a,"a"x',
        'x,y\r\nz,"',
        'a,"""',
        '"a" ,b',
        '"ok"\n"bad"x',
    ]:
        yield bad, False
    for _, doc in documents():
        yield doc, True


def verify(apps):
    count = 0
    for doc, valid in cases():
        expected = oracle(doc) if valid else b""
        for mode, app in apps.items():
            p = sp.run(
                [app, "0"], check=False, input=fixture(doc), stdout=sp.PIPE, timeout=15
            )
            if p.returncode != (0 if valid else 2) or p.stdout != expected:
                raise ValueError(
                    (mode, p.returncode, doc[:90], len(expected), len(p.stdout))
                )
        count += 1
    print(count, "cases passed per build:", *apps, flush=True)


def measure(apps):
    rng = random.Random(914)
    with (HERE / "measurements.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["kind", "round", "mode", "reps", "total_ns", "peak_kib"])
        for kind, doc in documents():
            buf = fixture(doc)
            for r in range(ROUNDS):
                for m in rng.sample(MODES, len(MODES)):
                    result = sp.check_output(
                        [apps[m], str(REPS)], input=buf, timeout=60
                    )
                    ns, peak = map(int, result.split())
                    out.writerow([kind, r, m, REPS, ns, peak])
            f.flush()
            print(kind, "done", flush=True)


def report():
    with (HERE / "measurements.csv").open() as f:
        records = list(csv.DictReader(f))
    assert len(records) == 3 * len(MODES) * ROUNDS
    for kind, doc in documents():
        size, cuts, rows = struct.unpack_from("<QQQ", oracle(doc))
        print(
            kind,
            len(doc.encode()),
            rows,
            cuts - 1,
            size,
            hashlib.sha256(doc.encode()).hexdigest(),
        )
        for m in MODES:
            group = [r for r in records if r["kind"] == kind and r["mode"] == m]
            assert sorted(int(r["round"]) for r in group) == list(range(ROUNDS))
            times = [int(r["total_ns"]) / int(r["reps"]) / 1000 for r in group]
            print(
                m,
                round(median(times), 2),
                "us",
                median(int(r["peak_kib"]) for r in group),
                "KiB",
            )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "action",
        choices=("run", "check", "sanitize", "report"),
        default="report",
        nargs="?",
    )
    action = cli.parse_args().action
    if action != "report":
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
            programs = build(Path(tmp), sanitize=action == "sanitize")
            verify(programs)
            if action == "run":
                measure(programs)
    if action in ("report", "run"):
        report()
