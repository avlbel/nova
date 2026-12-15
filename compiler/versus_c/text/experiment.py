"""Experimental backend for one immutable sequence of owned UTF-8 byte rows."""

import csv
import hashlib
import io
import json
import random
import struct
import subprocess as sp
import tempfile
from pathlib import Path

from reader import parse

HERE = Path(__file__).resolve().parent
FLAGS = ["-O3", "-march=native"]
MODES = ["c", "reuse", "cpp", "rust", "goose", "inline", "offsets"]
PLANS = parse((HERE / "readers.nova").read_text())


def documents():
    parts = ["Москва", "μs", "🌿", "naïve", "e\u0301", "大阪", "δ", "ok"]
    objects = [
        {
            "id": i,
            "label": ""
            if i % 29 == 0
            else f'{parts[i % 8]}: "{i}"\\\n' + "x" * (i % 21),
        }
        for i in range(16384)
    ]
    js = json.dumps(objects, ensure_ascii=True)
    yield "json", js, [x["label"] for x in json.loads(js)]
    s = io.StringIO(newline="")
    out = csv.writer(s)
    for i in range(4096):
        out.writerow(
            [
                str(i),
                parts[i % 8],
                "x,y",
                f'line\n"{i}"',
                "" if i % 2 else "z" * 11,
                "a" * (i % 160),
            ]
        )
    yield (
        "csv",
        s.getvalue(),
        [x for row in csv.reader(io.StringIO(s.getvalue(), newline="")) for x in row],
    )
    doc = "\n".join(
        f"{i} " + (" ".join(parts) + " ") * (6 + i % 18) if i % 37 else ""
        for i in range(8192)
    )
    yield "text", doc, doc.split("\n")


def prepare(rows, plan, seed, queries=None):
    raw = [x.encode("utf8", errors="strict") for x in rows]
    data = b"".join(raw)
    ends = []
    for row in raw:
        ends.append((ends[-1] if ends else 0) + len(row))
    rng = random.Random(seed)
    uses = PLANS[plan].uses
    scan = "scan" in uses
    if queries is None:
        queries = [
            rng.randrange(len(rows))
            for _ in range((1 if scan else 256) if "at" in uses else 0)
        ]
    if queries and "at" not in uses:
        raise ValueError("unexpected indexed access")
    if len(data) + 4 * len(rows) > 8 * 1024**2:
        raise ValueError("outside experiment stack budget")
    header = struct.pack("<III", len(data), len(rows), len(queries))
    buf = (
        header
        + data
        + struct.pack(f"<{len(ends)}I", *ends)
        + struct.pack(f"<{len(queries)}I", *queries)
    )
    h = 0
    for i in (list(range(len(raw))) if scan else []) + queries:
        h = (h * 65537 + sum(raw[i]) + len(raw[i]) * 257) % 1000000007
    return buf, int(scan), h


def build(d, sanitize=False):
    flags = (
        FLAGS
        if not sanitize
        else [
            "-O2",
            "-DVERIFY_ROWS",
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            "-no-pie",
        ]
    )
    cc = ["cc", *flags, "-I", HERE, "-I", HERE.parents[1], "-I", d]
    apps = {}
    sources = {ir.select(): ir.emit() for ir in PLANS.values()}
    for mode, source in sources.items():
        assert all(ir.emit(mode) == source for ir in PLANS.values())
        sp.run(
            [*cc, "driver.c", "-x", "c", "-", "-o", d / mode],
            check=True,
            input=source,
            text=True,
        )
        apps[mode] = d / mode
    if sanitize:
        return apps
    sp.run([*cc, "driver.c", "reuse.c", "-o", d / "reuse"], check=True)
    sp.run([*cc, "driver.c", "rows.c", "-o", d / "c"], check=True)
    sp.run(
        ["g++", *FLAGS, "-std=c++17", "-c", "rows.cpp", "-o", d / "cpp.o"], check=True
    )
    sp.run([*cc, "driver.c", d / "cpp.o", "-lstdc++", "-o", d / "cpp"], check=True)
    sp.run(
        [
            "rustc",
            "--edition=2021",
            "-Copt-level=3",
            "-Ctarget-cpu=native",
            "--crate-type=staticlib",
            "rows.rs",
            "-o",
            d / "rust.a",
        ],
        check=True,
    )
    sp.run(
        [*cc, "driver.c", d / "rust.a", "-lm", "-lpthread", "-ldl", "-o", d / "rust"],
        check=True,
    )
    sp.run(
        [
            "goose",
            "--standalone",
            "--header",
            d / "work.h",
            "-o",
            d / "work.c",
            "text.goose",
        ],
        check=True,
    )
    sp.run(
        [
            *cc,
            "-DGOOSE",
            "driver.c",
            d / "work.c",
            "-lm",
            "-pthread",
            "-ldl",
            "-o",
            d / "goose",
        ],
        check=True,
    )
    return {m: d / m for m in MODES}


def run(app, case, reps=1):
    buf, scan, h = case
    result = sp.check_output([app, str(reps), str(scan)], input=buf, timeout=60)
    values = list(map(int, result.split()))
    if values[0] != h:
        raise ValueError((app, h, values[0]))
    return values


def check(apps):
    for rows in [
        [],
        [""],
        ["a", "\0", "😃", "", "я", "e\u0301"],
        ["a" * i for i in (0, 1, 127, 128, 129, 16383, 16384, 16385)],
    ]:
        for plan in PLANS:
            case = prepare(
                rows,
                plan,
                7,
                [] if not rows or plan == "scan" else [len(rows) - 1, 0, 0],
            )
            for app in apps.values():
                run(app, case)


def benchmark(d):
    apps = build(d)
    check(apps)
    # Verify identical layout code. Do not rank two copies of the same assembly.
    for plan, ir in PLANS.items():
        assert apps[ir.select()].is_file()
        print(plan, ir.uses, ir.select(), flush=True)
    rng = random.Random(2741)
    with open("measurements.csv", "w") as f, open("inputs.csv", "w") as g:
        out = csv.writer(f, lineterminator="\n")
        meta = csv.writer(g, lineterminator="\n")
        meta.writerow(["kind", "input_bytes", "rows", "payload_bytes", "sha256"])
        out.writerow(
            [
                "kind",
                "plan",
                "round",
                "mode",
                "auto",
                "reps",
                "hash",
                "storage",
                "build_ns",
                "read_ns",
                "total_ns",
                "peak_kib",
            ]
        )
        for kind, doc, rows in documents():
            meta.writerow(
                [
                    kind,
                    len(doc.encode()),
                    len(rows),
                    sum(len(s.encode()) for s in rows),
                    hashlib.sha256(doc.encode()).hexdigest(),
                ]
            )
            for plan, ir in PLANS.items():
                reps = 4 if kind == "text" else 10
                for r in range(21):
                    case = prepare(rows, plan, 9123 + r)
                    for m in rng.sample(MODES, len(MODES)):
                        vals = run(apps[m], case, reps)
                        out.writerow(
                            [kind, plan, r, m, int(ir.select() == m), reps, *vals]
                        )
                f.flush()
                print(kind, plan, "passed", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        benchmark(Path(tmp))
