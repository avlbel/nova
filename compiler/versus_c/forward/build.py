"""Compile each kernel separately from the timing driver, without LTO."""
import subprocess as sp
from pathlib import Path

from versus_c.bounds.diagnose import BACKENDS, SCALAR
from versus_c.forward.controls import goose
from versus_c.forward.variants import FILTERS, TASKS, headers

HERE = Path(__file__).resolve().parent


def modes(task):
    yield from ("ir", "stream")
    if task in FILTERS or task == "flights":
        yield "zero"
    if task in FILTERS or task in ("simple", "summary"):
        yield from ("bound", "stream_bound")
    if task in FILTERS:
        yield "zero_bound"
    if task == "flights":
        yield "record"
    yield from ("c", "cpp", "goose")


def programs(task):
    for cc in BACKENDS:
        for mode in modes(task):
            yield cc, mode, "native"
        for opt in ("scalar", "v3"):
            if task in FILTERS:
                for mode in ("stream_bound", "zero_bound"):
                    yield cc, mode, opt
            elif task == "flights":
                for mode in ("stream", "zero"):
                    yield cc, mode, opt
    yield "rustc", "rust", "native"


def build(root):
    for task in TASKS:
        print("building", task, flush=True)
        d = root / task
        d.mkdir()

        def call(*args):
            sp.run(args, cwd=d, check=True)

        codes = dict(headers(task))
        assert set(codes) == set(modes(task)) - {"c", "cpp", "goose"}
        for mode, code in codes.items():
            (d / mode).mkdir()
            (d / mode / "generated.h").write_text(code)
        (d / "work.goose").write_text(goose(task))
        call("goose", "--standalone", "--header", "go.h", "-o", "go.c", "work.goose")
        rust = HERE.parent / "count/work.rs" if task in ("simple", "summary") else HERE / "work.rs"
        call("rustc", "--edition=2021", "-Copt-level=3", "-Ctarget-cpu=native",
             "--crate-type=staticlib", "--cfg", task, rust, "-o", "rust.a")
        for cc, mode, opt in programs(task):
            exe = d / f"{cc}-{mode}-{opt}"
            driver = HERE / "driver.c"
            flags = ["-O3", "-march=x86-64-v3" if opt == "v3" else "-march=native"]
            if opt == "scalar":
                flags.extend(SCALAR[cc])
            define = "-D" + task.upper()
            kernel = HERE / "kernel.c"
            libs = ["-lm", "-ldl", "-pthread"]
            if mode == "rust":
                call("gcc", *flags, driver, "rust.a", *libs, "-o", exe)
            elif mode == "goose":
                call(cc, *flags, "-I.", "-DGOOSE", define, driver, kernel, "go.c", *libs, "-o", exe)
            else:
                if task not in FILTERS:
                    kernel = HERE.parent / "stream/kernel.c"
                call(cc, *flags, "-std=c11", "-c", driver, "-o", "driver.o")
                if mode == "cpp":
                    call(BACKENDS[cc], *flags, "-std=c++17", "-x", "c++", define,
                         "-c", kernel, "-o", "cpp.o")
                    call(BACKENDS[cc], "driver.o", "cpp.o", "-o", exe)
                else:
                    options = ["-DNOVA", "-I", mode] if mode in codes else []
                    call(cc, *flags, "-std=c11", define, *options, "driver.o", kernel, "-o", exe)
            size = sp.check_output(["size", exe], text=True).splitlines()[1].split()
            yield task, cc, mode, opt, *size[:3]
