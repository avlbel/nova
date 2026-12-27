"""Public Blood slice exports on the two fixed Nova array workloads."""

import argparse
import json
import os
from pathlib import Path
from statistics import median
import subprocess as sp
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "zed"))
from batch import Batch, HOST, NATIVE, Scalar, ZIG, ZIG_FLAGS, build, cli, compile_one, digest, disassembly, program, ratios
from fields import PIE, TASKS, problem
from llvm_backend01 import backend

BLOOD = (HERE / "lib.blood").read_text()
PACKAGE = (HERE / "package.blood").read_bytes()
BOUNDARY = (HERE / "boundary.c").read_bytes()
FLAGS = ["--release", "--emit", "staticlib", "--emit-header", "out.h", "-o", "libcharges.a"]
MODES = (*NATIVE, "blood")
DRIVER = HOST.replace(b"#ifdef ZED", b"""#ifdef BLOOD
#include "out.h"
static inline __attribute__((always_inline)) void batch(size_t n, size_t *a, size_t *out) {
    uint64_t count = BLOOD(a, n, out, n);
    if (blood_last_trap_code() || count != n) abort();
}
#elif defined(ZED)""").replace(b"    batch(n,a,out);", b"""#ifdef BLOOD
    if (blood_thread_enter()) abort();
#endif
    batch(n,a,out);""", 1).replace(b"    free(a);", b"""#ifdef BLOOD
    blood_thread_leave();
#endif
    free(a);""")


class Kernel(Batch):
    def generate(self):
        if self.mode == "llvm":
            return backend.lower(self.text, library=True)[0]
        return super().generate()


def workload(task):
    sample = problem(task)
    sample.kernels = {
        m: Kernel(BLOOD if m == "blood" else program(m, task), m) for m in MODES
    }
    sample.pairs = tuple(("c", m) for m in MODES)
    for label, (xs, ys, reps) in sample.samples.items():
        sample.samples[label] = (xs, ys, reps // 2)
    return sample


def library(folder):
    folder.mkdir()
    sp.run(["git", "init", "-q"], cwd=folder, check=True)
    (folder / "lib.blood").write_text(BLOOD)
    (folder / "package.blood").write_bytes(PACKAGE)
    (folder / "boundary.c").write_bytes(BOUNDARY)

    def run(*cmd):
        sp.run(cmd, check=True, cwd=folder, timeout=180, stdout=sp.DEVNULL,
               env=dict(os.environ, BLOOD_CACHE_DIR=str(folder.parent / "cache")))

    run("blood", "check")
    run("blood", "test")
    run("blood", "build", "charges", *FLAGS)
    run("gcc", "-O2", "-std=c11", "boundary.c", "libcharges.a", "-lm", "-ldl",
        "-pthread", "-o", "boundary")
    run("./boundary")


def compile_app(folder, tool, kernel, sanitize, host):
    mode = kernel.mode
    if mode in ZIG:
        return compile_one(folder, tool, kernel, sanitize, host)
    if mode != "blood":
        if mode in ("nova", "llvm"):
            host = b"#define NOVA\n" + host
        return build(folder, tool, kernel, sanitize, host, object_flags=PIE)
    assert not sanitize
    folder.mkdir()
    lib = folder.parent / "charges"
    archive = lib / "libcharges.a"
    (folder / "driver.c").write_bytes(host)
    symbol = folder.name.split("_")[0]
    assert symbol in TASKS
    start = perf_counter_ns()
    sp.run(["gcc", "-O2", "-fPIC", "-std=c11", f"-DBLOOD={symbol}", "-I", lib,
            "driver.c", archive, "-lm", "-ldl", "-pthread", "-o", "app"],
           cwd=folder, check=True, timeout=60)
    elapsed = perf_counter_ns() - start
    exe = folder / "app"
    body = disassembly(exe, symbol)
    assert f"<{symbol}>" in disassembly(exe, "main")
    return dict(tool=tool, mode=mode, ns=elapsed, size=exe.stat().st_size,
                source=digest(BLOOD.encode()), payload=digest(kernel.generate().encode()),
                obj=digest(archive.read_bytes()), binary=digest(exe.read_bytes()),
                symbol=symbol, assembly=digest(body.encode()))


class Pilot(Scalar):
    options = PIE
    builder = staticmethod(compile_app)
    uninstrumented = Scalar.uninstrumented + tuple(ZIG) + ("blood",)

    def prepare(self, tmp, sanitize=False, inspect=False):
        if not sanitize:
            library(tmp / "charges")
            self.header = digest((tmp / "charges/out.h").read_bytes())
        return super().prepare(tmp, sanitize, inspect)

    def replay(self, root):
        env = json.loads((root / "env.json").read_text())
        assert env["package"] == digest(PACKAGE) and env["boundary"] == digest(BOUNDARY)
        assert env["object_flags"] == self.options and env["blood"] == FLAGS
        assert env["zig"] == ZIG_FLAGS and env["optimization"] == ZIG
        return super().replay(root)

    def metadata(self, cpu):
        env = super().metadata(cpu)
        for args in (["blood", "--version"], ["zig", "version"]):
            env["versions"][args[0]] = sp.check_output(args, text=True).strip()
        env.update(object_flags=self.options, blood=FLAGS, package=digest(PACKAGE),
                   header=self.header, boundary=digest(BOUNDARY), zig=ZIG_FLAGS,
                   optimization=ZIG)
        return env


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    for task in TASKS:
        for mode in MODES:
            rows = [g for (t, _, _, _, m), g in groups.items() if (t, m) == (task, mode)]
            vs = [ratios(g)[0] for g in rows]
            peak = max(row[4] for g in rows for row in g)
            ok = max(vs) <= 1.10 and peak <= 32768
            if mode == "c":
                ok = max(abs(v - 1) for v in vs) <= .05
            print(task, mode, f"{min(vs):.4f} {median(vs):.4f} {max(vs):.4f}", peak, ok)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--second", action="store_true")
    opts, sys.argv[1:] = parser.parse_known_args()
    study = Pilot({t: workload(t) for t in TASKS}, 201669 + opts.second, 24, DRIVER)
    cli(study, HERE / ("second" if opts.second else "first"), report)
