"""Re-use the D119 readers and retain the original ELF as a separate control."""

from pathlib import Path
import shutil
import subprocess as sp
import sys
from time import perf_counter_ns

from journal_build import (
    HERE,
    FLAGS,
    LINKS,
    LLD,
    SAN,
    app,
    command,
    digest,
    inspect,
    nova,
    runtime,
)

FILTERS = ("llvm", "solo", "orig")
IMMUTABLE = ("c", "mask", "cpp", "rust", "goose", "pair", "nova")
MODES = (*FILTERS, "call", "two", "keep", *IMMUTABLE)


def driver():
    source = (HERE / "journal.c").read_text()
    prefix, core = source.split('#include "compact_abi.h"')
    enums, core = core.split("#ifdef GOOSE", 1)
    core = core[core.index("static uint64_t stamp") :]
    setup, core = core.split("    size_t count = filter(&a);")
    check = core[core.index("    if (count > n") : core.index("    int64_t times")]
    assert check.count("count") == 3
    return (
        prefix
        + enums
        + '#include "direct_host.h"\n'
        + setup
        + """
    Totals out = aggregate(&a);
    uint64_t ns = stamp() - start;
    size_t count = out.count;
    int64_t times = out.times, values = out.values;
#ifdef MUTATES
    size_t length = count;
#else
    size_t length = n;
#endif
"""
        + check.replace("count != ", "length != ")
        + core[core.index("    printf(") :]
    )


def prepare(path, mode):
    if mode in FILTERS:
        text = app.source("rollback", "llvm")
        (path / "work.nova").write_text(text)
        return runtime.digest(text.encode())
    ext = {"rust": "rs", "goose": "goose", "cpp": "cpp", "nova": "nova"}.get(mode, "c")
    src = HERE / ("direct." + ext)
    shutil.copyfile(src, path / ("work." + ext))
    return digest(src)


def module(path, mode, flags):
    if mode in FILTERS:
        nova(path, "solo" if mode == "orig" else mode)
        return
    if mode == "rust":
        command(path, "rustc", *runtime.RUST, "work.rs", "-o", "work.o")
        return
    cpp = mode == "cpp"
    std = {"goose": "gnu11", "cpp": "c++20"}.get(mode, "c11")
    if mode == "goose":
        command(
            path,
            "goose",
            "--standalone",
            "--header",
            "go.h",
            "-o",
            "work.c",
            "work.goose",
        )
    if mode == "nova":
        command(
            path,
            sys.executable,
            "-S",
            HERE.parents[1] / "nova01.py",
            "--library",
            "--emit-c",
            "work.nova",
            "-o",
            "work.c",
        )
    defs = (
        ["-D" + mode.upper()] if mode in ("mask", "pair", "keep", "two", "call") else []
    )
    command(
        path,
        "g++" if cpp else "gcc",
        *flags,
        "-std=" + std,
        "-I",
        HERE,
        *defs,
        "-c",
        "work.cpp" if cpp else "work.c",
        "-o",
        "work.o",
    )


def shared(path, mode, flags):
    defs = []
    if mode not in IMMUTABLE:
        defs.append("-DMUTATES")
    if mode in FILTERS:
        defs.append("-DFILTER")
    if mode in ("nova", "pair"):
        defs.append("-DPAIR")
    if mode == "goose":
        defs.append("-DGOOSE")
    if mode == "orig":
        command(
            path, "gcc", *flags, "-std=c11", "-c", HERE / "journal.c", "-o", "host.o"
        )
    else:
        command(
            path,
            "gcc",
            *flags,
            "-std=c11",
            *defs,
            "-I.",
            "-I",
            HERE,
            "-c",
            "host.c",
            "-o",
            "host.o",
        )


def build(
    root, sanitize=False, *, variants=MODES, setup=prepare, emit=module, abi=None
):
    flags = FLAGS + (SAN if sanitize else [])
    ref = runtime.read(HERE / "journal19/builds.csv")
    old = {(r["mode"], r["link"]): r for r in ref}
    paths, builds, costs = {}, [], []
    if not sanitize:
        command(root, "gcc", "-O2", HERE / "journal_run.c", "-o", "run")
        linker = shutil.which(LLD)
        assert linker
        (root / "ld.lld").symlink_to(Path(linker).absolute())
    for mode in variants:
        if sanitize and mode in (*FILTERS, "rust"):
            continue
        path = root / mode
        path.mkdir()
        (path / "host.c").write_text(driver())
        src = setup(path, mode)
        binaries = {}
        for i in range(1 if sanitize else 4):
            start = perf_counter_ns()
            emit(path, mode, flags)
            t = perf_counter_ns()
            shared(path, mode if abi is None else abi(mode), flags)
            end = perf_counter_ns()
            obj = digest(path / "work.o")
            for link in ["ld"] if sanitize else LINKS[:: 1 if i % 2 == 0 else -1]:
                opts = ["-no-pie"] if sanitize else []
                if link == "lld":
                    opts += ["-B" + str(root) + "/", "-fuse-ld=lld"]
                t1 = perf_counter_ns()
                command(
                    path,
                    "gcc",
                    *flags,
                    *opts,
                    "host.o",
                    "work.o",
                    "-lm",
                    "-ldl",
                    "-lpthread",
                    "-o",
                    link,
                )
                elapsed = perf_counter_ns() - t1
                exe = path / link
                paths[mode, link] = exe
                if sanitize:
                    continue
                if i:
                    assert digest(exe) == binaries[link]
                    costs.append(
                        dict(
                            mode=mode,
                            link=link,
                            iteration=i,
                            module_ns=t - start,
                            host_ns=end - t,
                            link_ns=elapsed,
                        )
                    )
                    continue
                binaries[link] = digest(exe)
                info = inspect(exe, "solo" if mode == "orig" else mode)
                if mode in FILTERS:
                    baseline = old["solo" if mode == "orig" else mode, link]
                    assert (src, obj, info["hot"]) == (
                        baseline["source"],
                        baseline["obj"],
                        baseline["hot"],
                    )
                    if mode == "orig":
                        assert info["binary"] == baseline["binary"]
                symbols = sp.check_output(["nm", exe], text=True)
                assert (" select_rows\n" in symbols) == (mode == "call")
                if mode == "call":
                    assert "<select_rows>" in sp.check_output(
                        ["objdump", "-d", "--disassemble=fn_work", exe], text=True
                    )
                assert (
                    b"LLD" in sp.check_output(["readelf", "-p", ".comment", exe])
                ) == (link == "lld")
                builds.append(
                    dict(
                        mode=mode,
                        link=link,
                        source=src,
                        obj=obj,
                        host=digest(path / "host.o"),
                        **info,
                    )
                )
    if not sanitize:
        for modes in (
            ("c", "mask", "cpp", "rust"),
            ("call", "keep", "two"),
            ("llvm", "solo"),
            ("nova", "pair"),
        ):
            if set(variants).intersection(modes):
                assert len({r["host"] for r in builds if r["mode"] in modes}) == 1
    return paths, builds, costs
