"""Independent per-word ABI costs with two C controls, under a fixed host."""

import argparse
from pathlib import Path
import os
from statistics import median
import subprocess as sp
import tempfile
from time import perf_counter_ns

from build import target, write_object
from kernels import TASKS, SIZES, ORDERS, PAIRS, SEED, ROUNDS, case
from trials.repair.native import SAN
from versus_c.calls.measure import environment, read
from versus_c.pipeline.report import ratios, band
from versus_c.residue.kernels import TOOLCHAINS, digest, disassembly
from versus_c.residue.series import Study

HERE = Path(__file__).resolve().parent
FLAGS = ["-O2", "-fPIC"]
RUST = [
    "--crate-type=lib",
    "--edition=2021",
    "--emit=obj",
    "-Copt-level=2",
    "-Cpanic=abort",
    "-Crelocation-model=pic",
]


def driver():
    text = (HERE.parents[1] / "trials/repair/driver.c").read_text()
    start = text.index("#ifdef GOOSE")
    end = text.index("#endif", start) + len("#endif")
    return (
        text[:start]
        + """#ifdef GOOSE
#include "go.h"
#define fn_work apply
#else
extern size_t fn_work(size_t);
#endif

static void batch(size_t n, size_t *a, size_t *out) {
    for (size_t i = 0; i < n; i++) out[i] = fn_work(a[i]);
}"""
        + text[end:]
    ).encode()


def build(folder, tool, kernel, sanitize, host, *, object_flags=None):
    folder.mkdir()
    mode = kernel.mode
    (folder / "driver.c").write_bytes(host)

    def run(*cmd):
        sp.run(cmd, check=True, cwd=folder, timeout=90)

    cc = mode if mode in TOOLCHAINS else tool
    flags = (FLAGS if object_flags is None else object_flags).copy()
    if sanitize:
        flags.extend(SAN[:-1])
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    start = perf_counter_ns()
    text = kernel.generate()
    if kernel.backend == "llvm":
        write_object(text, folder / "work.o")
    elif mode == "rust":
        (folder / "work.rs").write_text(text)
        run("rustc", *RUST, "work.rs", "-o", "work.o")
    else:
        cpp = mode == "cpp"
        src = "work.cpp" if cpp else "work.c"
        if mode == "goose":
            (folder / "work.goose").write_text(text)
            run("goose", "--standalone", "--header", "go.h", "-o", src, "work.goose")
            text = (folder / src).read_text()
        else:
            (folder / src).write_text(text)
        compiler = {"gcc": "g++", "clang": "clang++"}[cc] if cpp else cc
        run(
            compiler,
            *flags,
            "-std=c++20" if cpp else "-std=gnu11" if mode == "goose" else "-std=c11",
            "-c",
            src,
            "-o",
            "work.o",
        )
    link = flags + ["-no-pie"] if sanitize else FLAGS
    run(
        cc if sanitize else "gcc",
        *link,
        "-std=c11",
        *(["-DGOOSE"] if mode == "goose" else []),
        "driver.c",
        "work.o",
        "-lm",
        "-ldl",
        "-lpthread",
        "-o",
        "app",
    )
    elapsed = perf_counter_ns() - start
    exe = folder / "app"
    symbol = "apply" if mode == "goose" else "fn_work"
    body = disassembly(exe, symbol)
    if not sanitize:
        assert ("<" + symbol + ">") in disassembly(exe, "main")
    return dict(
        tool=tool,
        mode=mode,
        ns=elapsed,
        size=exe.stat().st_size,
        source=digest(kernel.text.encode()),
        payload=digest(text.encode()),
        obj=digest((folder / "work.o").read_bytes()),
        binary=digest(exe.read_bytes()),
        symbol=symbol,
        assembly=digest(body.encode()),
    )


class Scalar(Study):
    builder = staticmethod(build)
    uninstrumented = ("llvm", "rust")

    def metadata(self, cpu):
        assert cpu == 0
        env = environment(cpu)
        env.update(
            seed=self.seed,
            rounds=self.rounds,
            driver=digest(self.driver_bytes),
            host="gcc",
            flags=FLAGS,
            rust=RUST,
            llvm=digest(Path(os.environ["NOVA_LLVM_LIB"]).read_bytes()),
        )
        return env

    def prepare(self, tmp, sanitize=False, inspect=False):
        target()
        paths, builds = {}, []
        for key, kernel in self.programs():
            name, tool, mode = key
            if sanitize and kernel.backend in self.uninstrumented:
                continue
            folder = tmp / "_".join(key)
            report = self.builder(folder, tool, kernel, sanitize, self.driver_bytes)
            builds.append(dict(case=name, **report))
            exe = folder / "app"
            paths[key] = exe
            task = self.cases[name]
            task.verify(exe, kernel)
            for xs, ys, _ in task.samples.values():
                assert self.invoke(exe, xs, 2)[0] == ys
            if inspect:
                print(*key, disassembly(exe, report["symbol"]), flush=True)
        print("checked", len(builds), flush=True)
        return paths, builds


def match(root, builds):
    for old, new in zip(read(root / "builds.csv"), builds, strict=True):
        assert old.keys() == new.keys()
        for k in old.keys() - {"ns"}:
            assert old[k] == str(new[k]), (new["case"], new["mode"], k, old[k], new[k])
    print("matched", len(builds))


def verdict(groups):
    print("pairs", sum(map(len, groups.values())))
    for tool in TOOLCHAINS:
        passed = 0
        for task in TASKS:
            for n in SIZES:
                controls = [
                    groups[task, tool, f"{n}-{label}", a, "llvm"]
                    for a in ("c", "gcc", "clang")
                    for label in ORDERS
                ]
                worst = max(ratios(g)[0] for g in controls)
                peak = max(row[4] for g in controls for row in g)
                ok = worst <= 1.10 and peak <= 32768
                passed += ok
                print(tool, task, n, ok, f"{(worst - 1) * 100:+.2f}", peak)
        print(tool, "passed", passed)
        for a, b in PAIRS:
            selected = [
                rows
                for (_, cc, _, m, n), rows in groups.items()
                if (cc, m, n) == (tool, a, b)
            ]
            d = [ratios(rows)[0] for rows in selected]
            print(
                tool,
                a,
                b,
                band(d),
                f"{(median(d) - 1) * 100:+.2f}",
                sum(abs(v - 1) > 0.05 for v in d),
                sum(v <= 1.10 for v in d),
            )


def cli(study, default, report):
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--data", type=Path, default=default)
    parser.add_argument("--match", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    if (
        not __debug__
        or (args.new and args.new.exists())
        or (args.sanitize and (args.match or args.new))
    ):
        parser.error("keep assertions, use a fresh directory, separate sanitizer runs")
    root = args.new or args.data
    if args.check or args.sanitize or args.match or args.new or args.inspect:
        with tempfile.TemporaryDirectory() as work:
            paths, builds = study.prepare(Path(work), args.sanitize, args.inspect)
            if args.new:
                study.run(root, paths, builds)
            if args.match:
                match(root, builds)
        if not (args.new or args.match):
            return
    report(study.replay(root))
    if args.details:
        study.report(root)


if __name__ == "__main__":
    study = Scalar({task: case(task) for task in TASKS}, SEED, ROUNDS, driver())
    cli(study, HERE / "runtime", verdict)
