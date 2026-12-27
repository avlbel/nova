"""One invoice call per vector, separate input/output storage."""

from functools import partial
import os
import argparse
import json
from pathlib import Path
import signal
from random import Random
from statistics import median
import subprocess as sp
import sys
from time import perf_counter_ns

from compare import HERE, ZED_FLAGS, ZIG, ZIG_FLAGS
from kernels import Kernel, case, edge_inputs, model, source
from runtime import FLAGS, Scalar, build, cli, digest, disassembly, ratios
from ir01 import checked_graphs
from llvm_backend01 import scalar, write
from trials.repair.native import invoke

CELLS = (HERE / "cells.c").read_bytes()
ABI = (HERE.parent / "llvm01/array_abi.h").read_text()
ADAPTER = (HERE / "batch.h").read_text().replace('#include "array_abi.h"', ABI)
DRIVER = (HERE.parents[1] / "trials/repair/driver.c").read_text()
HOST = DRIVER.replace("static void batch", "static inline __attribute__((always_inline)) void batch").replace("#ifdef GOOSE", ADAPTER + "\n#ifdef GOOSE", 1).replace(
    "#else\nvoid batch(size_t n, size_t *a, size_t *out);\n", ""
).encode()
ZED = ("single", "vector")
NATIVE = ("c", "cpp", "rust", "goose", "nova", "llvm", *ZIG)
SEEDS = (201662, 201663)


def lower(text):
    """Fixed-size experiment only. No resize operations, no alias promises."""
    def validate(ir):
        refs = [v.type for v in ir.ops if v.op == "param" and v.type in write.REFERENCES]
        if len(refs) > 1 and sorted(refs) != sorted(write.REFERENCES):
            raise scalar.Unsupported("expected one read and one write array")
        scalar.supported(ir, extra=write.exclusive_op)

    graphs = checked_graphs(text, library=True)
    return scalar.module(
        graphs, True, emitter=partial(write.Writer, choice="llvm"), validate=validate
    )


class Batch(Kernel):
    def generate(self):
        if self.mode == "llvm":
            return lower(self.text)
        if self.mode == "nova":
            return Kernel(self.text, "gcc").generate()
        return self.text


def program(mode, task="invoice"):
    text = source(task, mode)
    if mode in ("c", "cpp"):
        link = 'extern "C" ' if mode == "cpp" else ""
        return text.replace(link + "size_t fn_work", "static size_t charge") + link + """
void fn_work(size_t n, size_t *a, size_t *out) {
    for (size_t i = 0; i < n; ++i) out[i] = charge(a[i]);
}
"""
    if mode == "rust":
        return text.replace('#[no_mangle]\npub extern "C" fn fn_work', 'fn charge') + """
#[no_mangle]
pub unsafe extern "C" fn fn_work(n: usize, a: *const usize, out: *mut usize) {
    let xs = std::slice::from_raw_parts(a, n);
    let ys = std::slice::from_raw_parts_mut(out, n);
    for (x, y) in xs.iter().zip(ys.iter_mut()) {
        *y = charge(*x);
    }
}
"""
    if mode == "goose":
        return text.replace("export fn apply", "fn charge") + """
export fn apply(a: u64[:], out: u64[:]) -> i64 {
    var i: i64 = 0;
    while i < a.len {
        out[i] = charge(a[i]);
        i += 1;
    }
    return i;
}
"""
    if mode in ZIG:
        return (HERE / f"{task}.zig").read_text().replace("export fn fn_work", "fn charge") + """
export fn fn_work(n: usize, a: [*]const u64, out: [*]u64) void {
    for (0..n) |i| out[i] = charge(a[i]);
}
"""
    if mode in ZED:
        assert task == "invoice"
        return (HERE / ("batch.zed" if mode == "vector" else "invoice.zed")).read_text()
    assert mode in ("nova", "llvm")
    return text.replace("fn work", "fn charge") + """
fn work(a: &Array<usize>, out: &mut Array<usize>) -> usize {
    var i: usize = 0
    while i < a.len {
        out[i] = charge(a[i])
        i = i + 1
    }
    return i
}
"""


def verify(exe, kernel):
    def check(xs):
        ys = invoke(exe, xs)[0]
        assert ys == [model("invoice", x) for x in xs], (kernel.mode, len(xs))
    check([])
    check(edge_inputs())
    rng = Random(201661)
    for n in [30000] * 10 + [32768]:
        check([rng.getrandbits(64) for _ in range(n)])


def invoice(foreign):
    sample = case("invoice")
    modes = ("c", *ZED) if foreign else NATIVE
    sample.kernels = {m: Batch(program(m), m) for m in modes}
    sample.pairs = (
        (("c", "c"), ("c", "vector"), ZED) if foreign
        else tuple(("c", m) for m in modes)
    )
    sample.verify = verify
    for label, (xs, ys, reps) in sample.samples.items():
        sample.samples[label] = (xs, ys, reps // 4 if foreign else reps * 8)
    return sample


def compile_one(folder, tool, kernel, sanitize, host):
    mode = kernel.mode
    if mode not in (*ZIG, *ZED):
        if mode in ("nova", "llvm"):
            host = b"#define NOVA\n" + host
        return build(folder, tool, kernel, sanitize, host)
    assert not sanitize
    folder.mkdir()
    (folder / "driver.c").write_bytes(host)

    def run(*cmd):
        sp.run(cmd, check=True, cwd=folder, timeout=180, stdout=sp.DEVNULL)

    start = perf_counter_ns()
    if mode in ZED:
        (folder / "work.zed").write_text(kernel.text)
        obj = folder / "libwork.a"
        run("zedc", "build", "work.zed", *ZED_FLAGS, "-o", obj)
        symbol = "work_fn_work"
        options = ["-DZED"]
        if mode == "vector":
            (folder / "cells.c").write_bytes(CELLS)
            run("gcc", *FLAGS, "-std=c11", "-shared", "cells.c", "-o", "libnova_cells.so")
            options += ["-Wl,-rpath,$ORIGIN"]
        else:
            options += ["-DPER_WORD"]
    else:
        (folder / "work.zig").write_text(kernel.text)
        obj = folder / "work.o"
        run("zig", "build-obj", "work.zig", "-O", ZIG[mode], *ZIG_FLAGS, "-femit-bin=work.o")
        symbol = "fn_work"
        options = []
    run("gcc", *FLAGS, "-std=c11", *options, "driver.c", obj, "-lm", "-ldl", "-lpthread", "-o", "app")
    elapsed = perf_counter_ns() - start
    exe = folder / "app"
    body = disassembly(exe, symbol)
    assert f"<{symbol}>" in disassembly(exe, "main")
    return dict(
        tool=tool, mode=mode, ns=elapsed, size=exe.stat().st_size,
        source=digest(kernel.text.encode()), payload=digest(kernel.generate().encode()),
        obj=digest(obj.read_bytes()), binary=digest(exe.read_bytes()),
        symbol=symbol, assembly=digest(body.encode()),
    )


def verify_cells(exe):
    """Prove the measured bridge needs both operations, and visits each slot."""
    lib = exe.parent / "libnova_cells.so"
    backup = lib.with_suffix(".backup")
    lib.rename(backup)
    try:
        # Without the callback library a non-empty transfer must fail.
        command = [exe, "31", "2"]
        reject = sp.run(command, input=bytes(31 * 8), capture_output=True, timeout=10)
        assert reject.returncode == -signal.SIGABRT and not reject.stdout
        audit = b"""
#include <stdio.h>
#include <stdint.h>
static uint64_t reads, writes;
__attribute__((destructor)) static void report_counts(void) {
    fprintf(stderr, "%lu %lu\\n", reads, writes);
}
""" + CELLS.replace(b"return a[i];", b"if (i != reads++ % 31) abort(); return a[i];").replace(
            b"a[i] = x;", b"if (i != writes++ % 31) abort(); a[i] = x;"
        )
        sp.run(["gcc", *FLAGS, "-std=c11", "-shared", "-x", "c", "-", "-o", lib],
               input=audit, check=True)
        proof = sp.run(command, input=bytes(31 * 8), capture_output=True, timeout=10, check=True)
        assert proof.stderr.splitlines()[:-1] == [b"31 31"] * 3, proof.stderr
        assert proof.stdout == bytes(31 * 8)
    finally:
        backup.replace(lib)


class Matrix(Scalar):
    builder = staticmethod(compile_one)
    uninstrumented = Scalar.uninstrumented + tuple(ZIG) + ZED

    def prepare(self, tmp, sanitize=False, inspect=False):
        paths, builds = super().prepare(tmp, sanitize, inspect)
        for build_info in builds:
            key = tuple(build_info[k] for k in ("case", "tool", "mode"))
            exe = paths[key]
            if key[-1] == "vector":
                verify_cells(exe)
                lib = exe.parent / "libnova_cells.so"
                build_info.update(shared=digest(lib.read_bytes()), shared_bytes=lib.stat().st_size)
            else:
                build_info.update(shared="-", shared_bytes=0)
        return paths, builds

    def metadata(self, cpu):
        env = super().metadata(cpu)
        if "vector" in self.cases["invoice"].kernels:
            env["versions"]["zedc"] = sp.check_output(["zedc", "--version"], text=True).strip()
            env.update(zed=ZED_FLAGS, cells=digest(CELLS),
                       zed_runtime=digest(Path(os.environ["ZED_RT_ARCHIVE"]).read_bytes()))
        else:
            env["versions"]["zig"] = sp.check_output(["zig", "version"], text=True).strip()
            env.update(zig=ZIG_FLAGS, optimization=ZIG)
        return env

    def replay(self, root):
        if "vector" in self.cases["invoice"].kernels:
            assert json.loads((root / "env.json").read_text())["cells"] == digest(CELLS)
        return super().replay(root)


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    print("tool a b min median worst peak_KiB pass")
    for tool, a, b in sorted({(cc, a, b) for _, cc, _, a, b in groups}):
        rows = [g for (_, cc, _, x, y), g in groups.items() if (cc, x, y) == (tool, a, b)]
        values = [ratios(g)[0] for g in rows]
        peak = max(row[4] for g in rows for row in g)
        ok = max(values) <= 1.10 and peak <= 32768
        if a == "single":
            ok = max(ratios(g)[0] for (_, cc, label, x, _), g in groups.items()
                     if cc == tool and x == a and label.startswith("8191-")) <= .50
        if a == b:
            ok = max(abs(v - 1) for v in values) <= .05
        print(tool, a, b, f"{min(values):.4f} {median(values):.4f} {max(values):.4f}", peak, ok)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--foreign", action="store_true")
    parser.add_argument("--second", action="store_true")
    opts, sys.argv[1:] = parser.parse_known_args()
    name = "foreign" if opts.foreign else "native"
    study = Matrix({"invoice": invoice(opts.foreign)}, SEEDS[opts.second], 24, HOST)
    cli(study, HERE / (name + ("2" if opts.second else "1")), report)
