"""Nova byte scans beyond CSV. Linux x86-64, little endian, AVX2 + AVX-512F."""

import csv
import hashlib
import json
import random
import statistics
import struct
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from nova01 import Compiler

ROUNDS = 21
REPS = 12
MODES = ("nova", "scans", "pack", "compress", "c", "vector", "cpp", "rust", "goose")


def modes(op):
    return [
        m
        for m in MODES
        if m not in (("scans", "vector") if op == 4 else ("pack", "compress"))
    ]


def build(d, sanitize=False):
    cc = ["cc", "-O3", "-march=native", "-I", d]
    if sanitize:
        cc += [
            "-O2",
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            "-no-pie",
        ]
    apps = {}

    def call(*args):
        sp.run(args, check=True, cwd=HERE)

    def app(name, *args):
        apps[name] = d / name
        call(*cc, "driver.c", *args, "-o", apps[name])

    for fast in [False, True]:
        compiler = Compiler(
            (HERE / "work.nova").read_text(), opt_ranges=True, opt_scans=fast
        )
        code = compiler.build(True)
        selected = {
            name for name, info in compiler.info.items() if "byte_scans" in info
        }
        assert selected == ({"strings", "logs", "matches"} if fast else set())
        (d / "generated.h").write_text(code)
        app("scans" if fast else "nova", "bridge.c")
    lanes = [[i for i in range(8) if mask & (1 << i)] or [0] for mask in range(256)]
    (d / "lanes.inc").write_text(
        "".join("{" + ",".join(map(str, row)) + "},\n" for row in lanes)
    )
    app("pack", "-DPACK256", "bridge.c")
    app("compress", "-DCOMPACT512", "bridge.c")
    if sanitize:
        app("literal", "literal.c")
        return apps
    app("c", "work.c")
    app("vector", "-DVECTOR", "-I", HERE.parents[1], "work.c")
    call(
        "g++",
        "-x",
        "c++",
        "-std=c++17",
        "-O3",
        "-march=native",
        "-c",
        "work.c",
        "-o",
        d / "cpp.o",
    )
    app("cpp", d / "cpp.o", "-lstdc++")
    call(
        "rustc",
        "--edition=2021",
        "-Copt-level=3",
        "-Ctarget-cpu=native",
        "--crate-type=staticlib",
        "work.rs",
        "-o",
        d / "rust.a",
    )
    app("rust", d / "rust.a", "-lm", "-ldl", "-pthread")
    call(
        "goose", "--standalone", "--header", d / "go.h", "-o", d / "go.c", "work.goose"
    )
    app("goose", "-DGOOSE", "bridge.c", d / "go.c", "-lm", "-ldl", "-pthread")
    return apps


def encoded(xs):
    return json.dumps(xs, ensure_ascii=False, separators=(",", ":")).encode()


def numbers(xs):
    return struct.pack(f"<{len(xs)}i", *xs)


def cases():
    rng = random.Random(4497)
    yield "json_short", 0, encoded(["id" + str(i) for i in range(40000)])
    yield (
        "json_long",
        0,
        encoded([("путь 東京 /" * (16 + i % 25)) for i in range(1250)]),
    )
    yield "json_esc", 0, encoded(['"abc\\a\n\x02' * (1 + i % 7) for i in range(9000)])
    for name, length, rows in [("log_short", 6, 40000), ("log_long", 200, 3800)]:
        yield (
            name,
            1,
            b"\n".join(
                (b"ERR " if i % 7 == 0 else b"INF ")
                + b"a" * (length + rng.randrange(length))
                for i in range(rows)
            ),
        )
    yield "search_rare", 2, (b"event data " * 80 + b"ERR ") * 900
    yield "search_dense", 2, b"EEEE ERR EER ER ERRE " * 30000
    yield "ascii", 3, b"data " * 180000
    yield "utf8", 3, ("Москва e\u0301 🪐 大阪 " * 30000).encode()
    words = [
        "ERROR",
        "ERR ",
        "é",
        "next",
        "ログ",
        "Ель",
        "OK",
        "ZONE",
        "ERROR_CODE",
        "E",
        "π",
    ]
    rows = [" ".join(rng.choices(words, k=rng.randrange(1, 40))) for _ in range(6000)]
    yield (
        "json_mixed",
        0,
        encoded([row + rng.choice(["", "\n", '"', "\\"]) for row in rows]),
    )
    yield "log_mixed", 1, "\n".join(rows).encode()
    yield "search_mixed", 2, "\n".join(rows).encode()
    yield "utf8_mixed", 3, "\n".join(rows).encode()
    rng = random.Random(4497)
    for percent in (1, 50, 99):
        yield (
            "keep_" + str(percent),
            4,
            numbers(
                [
                    (1 if rng.randrange(100) < percent else -1)
                    * rng.randrange(1, 2**31)
                    for _ in range(220000)
                ]
            ),
        )


def oracle(op, data):
    if op == 0:
        try:
            obj = json.loads(data.decode())
        except ValueError:
            return 0, b""
        return (
            len(obj) + 1
            if isinstance(obj, list) and all(isinstance(s, str) for s in obj)
            else 0
        ), b""
    if op == 1:
        return sum(row.startswith(b"ERR ") for row in data.split(b"\n")), b""
    if op == 2:
        return data.count(b"ERR "), b""
    if op == 3:
        return len(data.decode()), b""
    kept = [x for (x,) in struct.iter_unpack("<i", data) if x >= 0]
    return len(kept), numbers(kept) + b"\xa5" * (len(data) - len(kept) * 4)


def probes():
    for s in [
        b"",
        b"[]",
        b" [  ]\n",
        b"[4]",
        b"[null]",
        b'["x",]',
        b'["x"]x',
        b'["a" "b"]',
        b'["a\x01"]',
        rb'["\x00"]',
        rb'["\u12"]',
        rb'["\u123G"]',
        rb'["\uabcd","\n","\/"]',
        b'["bad\\',
    ]:
        yield 0, s
    for length in (
        0,
        1,
        7,
        8,
        15,
        16,
        17,
        30,
        31,
        32,
        33,
        39,
        40,
        63,
        64,
        65,
        95,
        96,
        127,
    ):
        p = b"a" * length
        yield 0, encoded([p.decode() + "\\", "東京", '"'])
        yield 0, b'["' + p + b'\x00"]'
        yield 1, p + b"\nERR one\n\nERR "
        yield 2, p + b"ERR ERR E"
        yield 3, p + "雨é🪐e\u0301".encode()
        yield 4, numbers(([-2147483648, 0, 2147483647, -1] * 32)[:length])
    for op in range(5):
        yield op, b""


def invoke(app, op, data, reps=0):
    return sp.check_output(
        [app, str(op), str(len(data) // (4 if op == 4 else 1)), str(reps)],
        input=data,
        timeout=10,
    )


def verify(apps, op, data):
    count, output = oracle(op, data)
    for m in modes(op):
        if m in apps and invoke(apps[m], op, data) != struct.pack("<Q", count) + output:
            raise ValueError((op, m, data[:80], len(data), count))
    return count


def sanitize(d):
    apps = build(d, sanitize=True)
    for op, data in list(probes()) + [(op, data) for _, op, data in cases()]:
        verify(apps, op, data)
        if op == 2:
            assert invoke(apps["literal"], 2, data) == data.count(b"ERR ").to_bytes(
                8, "little"
            )
    for i in range(100):
        sample = b"x" * i + b"ERR ERR "
        assert invoke(apps["literal"], 2, sample) == (2).to_bytes(8, "little")
    for mask in range(256):
        data = numbers([v if mask >> v & 1 else -v - 1 for v in range(8)] * 2)
        verify(apps, 4, data)
    print("Sanitizers passed including all 256 masks and 100 literal offsets")


def run(d):
    apps = build(d)
    for op, data in probes():
        verify(apps, op, data)
    print("verified", len(list(probes())), "probes", flush=True)
    rng = random.Random(1234)
    with (d / "results.csv").open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["case", "round", "mode", "reps", "total_ns", "peak_kib"])
        for name, op, data in cases():
            count = verify(apps, op, data)
            ms = modes(op)
            for r in range(ROUNDS):
                for m in rng.sample(ms, len(ms)):
                    ns, kb, result = map(int, invoke(apps[m], op, data, REPS).split())
                    if result != count:
                        raise ValueError((m, name, result, count))
                    out.writerow([name, r, m, REPS, ns, kb])
            print(name, "done", flush=True)
    (HERE / "results.csv").write_bytes((d / "results.csv").read_bytes())


def report():
    rows = list(csv.DictReader((HERE / "results.csv").read_text().splitlines()))
    total = 0
    for name, op, data in cases():
        print(name, len(data), hashlib.sha256(data).hexdigest())
        t = {}
        for m in modes(op):
            g = [r for r in rows if r["case"] == name and r["mode"] == m]
            assert [int(r["round"]) for r in g] == list(range(ROUNDS))
            total += len(g)
            t[m] = [int(r["total_ns"]) / int(r["reps"]) / 1000 for r in g]
            print(
                m,
                round(statistics.median(t[m]), 2),
                statistics.median(int(r["peak_kib"]) for r in g),
            )
        key = "pack" if op == 4 else "scans"
        for ref in ("nova", "goose", "c", "rust"):
            ratios = [a / b for a, b in zip(t[key], t[ref])]
            print(
                ref,
                "paired %",
                *[round((x - 1) * 100, 1) for x in statistics.quantiles(ratios, n=4)],
                "wins",
                sum(x < 1 for x in ratios),
            )
    assert total == len(rows)


if __name__ == "__main__":
    if sys.argv[1:] == ["--sanitize"]:
        with tempfile.TemporaryDirectory() as tmp:
            sanitize(Path(tmp))
        sys.exit(0)
    if sys.argv[1:] == ["--run"]:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp))
    report()
