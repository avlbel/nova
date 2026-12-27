"""Public scalar C ABI of Zed and Zig alongside the LLVM01 controls."""

import os
from pathlib import Path
from statistics import median
import subprocess as sp
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "llvm01"))
from runtime import FLAGS, Scalar, build, cli, digest, disassembly, driver, ratios
from kernels import Kernel, MODES, ROUNDS, SEED, case

ZIG = {"safe": "ReleaseSafe", "fast": "ReleaseFast"}
EXTRA = ("zed", *ZIG)
TASKS = ("invoice",)  # See probe.py for the excluded branch task.
ZED_FLAGS = ["--c-library", "--opt", "release"]
ZIG_FLAGS = ["-fPIC", "-fstrip", "-fllvm"]
HOST = driver().replace(
    b"#ifdef GOOSE",
    b"""#ifdef ZED
#include "work.h"
static inline size_t fn_work(size_t x) {
    struct work_fn_work_result r = work_fn_work(x);
    if (r.tag != work_fn_work_result_ok) abort();
    return r.value;
}
#elif defined(GOOSE)""",
    1,
)


def extended(task):
    sample = case(task)
    for mode in EXTRA:
        ext = "zig" if mode in ZIG else "zed"
        sample.kernels[mode] = Kernel((HERE / f"{task}.{ext}").read_text(), mode)
    sample.pairs = tuple(("c", m) for m in sample.kernels)
    return sample


def compile_one(folder, tool, kernel, sanitize, host):
    mode = kernel.mode
    if mode not in EXTRA:
        return build(folder, tool, kernel, sanitize, host)
    assert not sanitize
    folder.mkdir()
    (folder / "driver.c").write_bytes(host)

    def run(*cmd):
        sp.run(cmd, check=True, cwd=folder, timeout=180, stdout=sp.DEVNULL)

    start = perf_counter_ns()
    if mode == "zed":
        (folder / "work.zed").write_text(kernel.text)
        obj = folder / "libwork.a"
        run("zedc", "build", "work.zed", *ZED_FLAGS, "-o", obj)
        symbol = "work_fn_work"
        defines = ["-DZED"]
    else:
        (folder / "work.zig").write_text(kernel.text)
        obj = folder / "work.o"
        run("zig", "build-obj", "work.zig", "-O", ZIG[mode], *ZIG_FLAGS, "-femit-bin=work.o")
        symbol = "fn_work"
        defines = []
    run("gcc", *FLAGS, "-std=c11", *defines, "driver.c", obj, "-lm", "-ldl", "-lpthread", "-o", "app")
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


class Extended(Scalar):
    builder = staticmethod(compile_one)
    uninstrumented = Scalar.uninstrumented + EXTRA

    def metadata(self, cpu):
        env = super().metadata(cpu)
        for args in (["zedc", "--version"], ["zig", "version"]):
            env["versions"][args[0]] = sp.check_output(args, text=True).strip()
        env.update(zed=ZED_FLAGS, zig=ZIG_FLAGS, optimization=ZIG,
                   zed_runtime=digest(Path(os.environ["ZED_RT_ARCHIVE"]).read_bytes()))
        return env


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    print("task mode min median worst peak_KiB pass")
    for task in TASKS:
        for mode in (*MODES, *EXTRA):
            rows = [g for (t, _, _, _, m), g in groups.items() if (t, m) == (task, mode)]
            values = [ratios(g)[0] for g in rows]
            peak = max(row[4] for g in rows for row in g)
            ok = max(values) <= 1.10 and peak <= 32768
            print(task, mode, f"{min(values):.4f} {median(values):.4f} {max(values):.4f}", peak, ok)
            if mode == "c" and max(abs(v - 1) for v in values) > 0.05:
                print("C/C outside 5%")


if __name__ == "__main__":
    study = Extended({task: extended(task) for task in TASKS}, SEED, ROUNDS, HOST)
    cli(study, HERE / "data", report)
