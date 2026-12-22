"""Build the same six D117 filters into two ordinary Linux executables each."""

import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
from time import perf_counter_ns

from fields_time import app, region, runtime, section

HERE = runtime.HERE
MODES = ("llvm", "c", "cpp", "rust", "goose", "solo")
LINKS = ("ld", "lld")
FLAGS = ["-O2", "-fPIC"]
SAN = [
    "-fsanitize=address,undefined",
    "-fno-sanitize-recover=all",
    "-fno-omit-frame-pointer",
]
LLD = os.environ.get("LLD", "ld.lld")


def digest(path):
    return runtime.digest(path.read_bytes())


def command(folder, *cmd):
    sp.run(cmd, check=True, cwd=folder)


def nova(folder, mode):
    args = ["--llvm-neighbor"] if mode == "solo" else []
    command(
        folder,
        sys.executable,
        "-S",
        HERE.parents[1] / "nova01.py",
        "--backend",
        "llvm",
        "--library",
        "--object",
        *args,
        "work.nova",
        "-o",
        "work.o",
    )


def refusal(folder):
    src = app.source("rollback", "llvm") + "\nfn extra() -> usize { return 7 }\n"
    (folder / "work.nova").write_text(src)
    nova(folder, "llvm")
    original = digest(folder / "work.o")
    nova(folder, "solo")
    assert original == digest(folder / "work.o")
    return original


def inspect(exe, mode):
    name = "apply" if mode == "goose" else "fn_work"
    symbols = sp.check_output(["nm", "-S", exe], text=True)
    (symbol,) = [
        row.split() for row in symbols.splitlines() if row.endswith(" " + name)
    ]
    entry, length = (int(s, 16) for s in symbol[:2])
    info = sp.check_output(["objdump", "-h", exe], text=True)
    (start,) = [
        int(s.split()[3], 16) for s in info.splitlines() if s.split()[1:2] == [".text"]
    ]
    code = section(exe, ".text")
    body = code[entry - start : entry - start + length]
    assert len(body) == length and "<" + name + ">" in sp.check_output(
        ["objdump", "-d", "--disassemble=main", exe], text=True
    )
    loop, hot = 0, "-"
    if mode == "solo":
        delta, data = region(body)
        loop, hot = entry + delta, runtime.digest(data)
        assert not loop % 64
    return dict(
        binary=digest(exe),
        size=exe.stat().st_size,
        entry=entry,
        length=length,
        body=runtime.digest(body),
        loop=loop,
        hot=hot,
    )


def build(root, sanitize=False):
    """Compile the shared host with each module. Time module and link commands separately."""
    paths, builds, costs = {}, [], []
    previous = {}
    flags = FLAGS + (SAN if sanitize else [])
    ref = runtime.read(HERE / "fields_rollback19/builds.csv")
    if not sanitize:
        command(root, "gcc", "-O2", HERE / "journal_run.c", "-o", "run")
        linker = shutil.which(LLD)
        assert linker
        (root / "ld.lld").symlink_to(Path(linker).absolute())
    for mode in MODES:
        if sanitize and mode in ("llvm", "solo", "rust"):
            continue
        folder = root / mode
        folder.mkdir()
        text = app.source("rollback", mode)
        ext = dict(c="c", cpp="cpp", goose="goose", rust="rs").get(mode, "nova")
        (folder / ("work." + ext)).write_text(text)
        for iteration in range(1 if sanitize else 4):
            t0 = perf_counter_ns()
            if mode in ("llvm", "solo"):
                nova(folder, mode)
            elif mode == "rust":
                command(folder, "rustc", *runtime.RUST, "work.rs", "-o", "work.o")
            else:
                if mode == "goose":
                    command(
                        folder,
                        "goose",
                        "--standalone",
                        "--header",
                        "go.h",
                        "-o",
                        "work.c",
                        "work.goose",
                    )
                cpp = mode == "cpp"
                std = {"c": "c11", "cpp": "c++20", "goose": "gnu11"}[mode]
                command(
                    folder,
                    "g++" if cpp else "gcc",
                    *flags,
                    "-std=" + std,
                    "-c",
                    "work.cpp" if cpp else "work.c",
                    "-o",
                    "work.o",
                )
            elapsed = perf_counter_ns() - t0
            obj = digest(folder / "work.o")
            if not sanitize and mode in ("llvm", "solo"):
                assert {(v["source"], v["obj"]) for v in ref if v["base"] == mode} == {
                    (runtime.digest(text.encode()), obj)
                }
            goose = ["-DGOOSE", "-I."] if mode == "goose" else []
            t1 = perf_counter_ns()
            command(
                folder,
                "gcc",
                *flags,
                "-std=c11",
                *goose,
                "-c",
                HERE / "journal.c",
                "-o",
                "host.o",
            )
            host_ns = perf_counter_ns() - t1
            links = LINKS if iteration % 2 == 0 else LINKS[::-1]
            for link in ["ld"] if sanitize else links:
                opts = ["-no-pie"] if sanitize else []
                if link == "lld":
                    opts += ["-B" + str(root) + "/", "-fuse-ld=lld"]
                exe = folder / link
                t2 = perf_counter_ns()
                command(
                    folder,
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
                link_ns = perf_counter_ns() - t2
                key = mode, link
                if iteration:
                    costs.append(
                        dict(
                            mode=mode,
                            link=link,
                            iteration=iteration,
                            filter_ns=elapsed,
                            host_ns=host_ns,
                            link_ns=link_ns,
                        )
                    )
                    assert digest(exe) == previous[key]
                    continue
                paths[key] = exe
                if sanitize:
                    continue
                previous[key] = digest(exe)
                assert (
                    b"Linker: Debian LLD"
                    in sp.check_output(["readelf", "-p", ".comment", exe])
                    or b"Linker: LLD" in exe.read_bytes()
                ) == (link == "lld")
                info = inspect(exe, mode)
                if mode == "solo":
                    assert {v["hot"] for v in ref if v["base"] == "solo"} == {
                        info["hot"]
                    }
                builds.append(
                    dict(
                        mode=mode,
                        link=link,
                        source=runtime.digest(text.encode()),
                        obj=obj,
                        host=digest(folder / "host.o"),
                        **info,
                    )
                )
    if not sanitize:
        assert len({b["host"] for b in builds if b["mode"] != "goose"}) == 1
        for mode in MODES:
            assert len({b["obj"] for b in builds if b["mode"] == mode}) == 1
    return paths, builds, costs
