"""Cross-call range inference, lookup and private scratch storage. Linux x86-64."""

import csv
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
from propagate01 import optimize

WIDTHS = {65: 8, 4096: 16}
SIZES = (32768, 1000000)
ROUNDS = 17
MODES = (
    "base",
    "checks",
    "storage",
    "both",
    "fused",
    "direct",
    "c",
    "cpp",
    "rust",
    "goose",
    "c_small",
    "cpp_small",
    "rust_small",
    "goose_small",
    "c_direct",
    "cpp_direct",
    "rust_direct",
    "goose_direct",
)


def source(name, channels):
    return (
        (HERE / name)
        .read_text()
        .replace("% 65", f"% {channels}")
        .replace(" 194", f" {3 * channels - 1}")
    )


def inputs(d):
    rng = random.Random(5801)
    events = [0, 64, 65, 4095, 4096, 2**64 - 1] + [
        rng.getrandbits(64) for _ in range(max(SIZES) - 6)
    ]
    for channels in WIDTHS:
        weights = [rng.randrange(10001) for _ in range(3 * channels - 1)]
        for n in SIZES:
            answer = sum(weights[3 * (x % channels) + 1] for x in events[:n])
            (d / f"data{channels}_{n}").write_bytes(
                struct.pack(
                    f"<{3 + n + len(weights)}Q",
                    n,
                    len(weights),
                    answer,
                    *events[:n],
                    *weights,
                )
            )
            print(channels, n, answer, flush=True)


def build(d):
    def call(*args):
        sp.run(args, cwd=HERE, check=True)

    stats = {}
    for channels, width in WIDTHS.items():

        def app(mode, *args, channels=channels):
            exe = d / f"{mode}{channels}"
            call("cc", "-O3", "-march=native", "-I", d, "driver.c", *args, "-o", exe)
            stats[exe.name] = int(
                sp.check_output(["size", exe], text=True).splitlines()[1].split()[0]
            )

        src = source("work.nova", channels)
        direct = src.split("fn report(")[0] + source("direct.nova", channels)
        for mode in MODES[:6]:
            if mode == "base":
                compiler = Compiler(src)
            else:
                compiler, trace = optimize(
                    direct if mode == "direct" else src,
                    pack=mode in ("storage", "both", "fused"),
                    fuse_lookup=mode == "fused",
                    eliminate=mode != "storage",
                )
                funcs = trace["functions"]
                assert funcs["encode"]["result"] == (1, 3 * channels - 2)
                assert funcs["report"]["index_checks_removed"] == int(mode != "storage")
                assert funcs["encode"]["overflow_checks_removed"] == int(
                    mode != "storage"
                )
                assert funcs["report"]["fused"] == (mode == "fused")
                if mode == "fused":
                    assert funcs["report"]["storage_bits"] == width
                    (d / f"trace{channels}.json").write_text(
                        json.dumps(trace, indent=2) + "\n"
                    )
            (d / "generated.h").write_text(compiler.build(library=True))
            app(mode, "bridge.c")
        for bits in (64, width, None):
            suffix = "_direct" if bits is None else "" if bits == 64 else "_small"
            flags = [
                "-O3",
                "-march=native",
                f"-DCHANNELS={channels}",
                f"-DCELL=uint{bits or 64}_t",
                *(["-DDIRECT"] if bits is None else []),
            ]
            app("c" + suffix, *flags, "work.c")
            call(
                "g++",
                "-x",
                "c++",
                "-std=c++17",
                *flags,
                "-c",
                "work.c",
                "-o",
                d / "cpp.o",
            )
            app("cpp" + suffix, d / "cpp.o", "-lstdc++")
            text = source("work.rs", channels).replace(
                "Cell = u64", f"Cell = u{bits or 64}"
            )
            (d / "work.rs").write_text(text)
            call(
                "rustc",
                "--edition=2021",
                *(["--cfg", "direct"] if bits is None else []),
                "-Copt-level=3",
                "-Ctarget-cpu=native",
                "--crate-type=staticlib",
                d / "work.rs",
                "-o",
                d / "rust.a",
            )
            app("rust" + suffix, d / "rust.a", "-lm", "-ldl", "-lpthread")
            text = source("work.goose", channels)
            if bits is None:
                text = text.split("export fn report(")[0] + source(
                    "direct.goose", channels
                )
            elif bits != 64:
                text = text.replace("ids: u64", f"ids: u{bits}").replace(
                    "ids.push(encode(events[i]))",
                    f"ids.push(encode(events[i]) as! u{bits})",
                )
            (d / "work.goose").write_text(text)
            call(
                "goose",
                "--standalone",
                "--header",
                d / "go.h",
                "-o",
                d / "go.c",
                d / "work.goose",
            )
            app(
                "goose" + suffix,
                "-DGOOSE",
                "bridge.c",
                d / "go.c",
                "-lm",
                "-ldl",
                "-lpthread",
            )
        print("built", channels, flush=True)
    (d / "sizes.json").write_text(json.dumps(stats, indent=2) + "\n")


def measure(d):
    rng = random.Random(5802)
    jobs = [(c, n) for c in WIDTHS for n in SIZES]
    modes = list(MODES)
    with (d / "results.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(["round", "channels", "n", "mode", "reps", "ns", "hwm_kib"])
        for r in range(ROUNDS):
            rng.shuffle(jobs)
            for c, n in jobs:
                rng.shuffle(modes)
                for mode in modes:
                    stats = sp.check_output(
                        [d / f"{mode}{c}", d / f"data{c}_{n}"], text=True
                    ).split()
                    w.writerow([r, c, n, mode, *stats])
            out.flush()
            print(r + 1, flush=True)


def report(d):
    with (d / "results.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(WIDTHS) * len(SIZES) * len(MODES) * ROUNDS
    for c in WIDTHS:
        for n in SIZES:
            times = {}
            for mode in MODES:
                part = [
                    x
                    for x in rows
                    if (int(x["channels"]), int(x["n"]), x["mode"]) == (c, n, mode)
                ]
                assert [int(r["round"]) for r in part] == list(range(ROUNDS))
                times[mode] = [int(x["ns"]) / int(x["reps"]) / 1e6 for x in part]
                print(
                    c,
                    n,
                    mode,
                    round(statistics.median(times[mode]), 4),
                    statistics.median(int(x["hwm_kib"]) for x in part),
                )
            for variant, references in (
                ("both", ("base", "checks", "storage", "goose_small")),
                (
                    "fused",
                    (
                        "base",
                        "both",
                        "direct",
                        "goose_direct",
                        "rust_direct",
                        "c_direct",
                        "cpp_direct",
                    ),
                ),
            ):
                for mode in references:
                    ratios = [a / b for a, b in zip(times[variant], times[mode])]
                    print(
                        variant,
                        "vs",
                        mode,
                        sum(x < 1 for x in ratios),
                        round(100 * (statistics.median(ratios) - 1), 2),
                    )


if __name__ == "__main__":
    if "--run" in sys.argv:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            inputs(d)
            build(d)
            measure(d)
            report(d)
            for name in ("results.csv", "sizes.json", "trace65.json", "trace4096.json"):
                (HERE / name).write_bytes((d / name).read_bytes())
    else:
        report(HERE)
