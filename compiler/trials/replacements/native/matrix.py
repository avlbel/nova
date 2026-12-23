"""Build the real --library callers and check every ABI on the whole domain."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import desk  # noqa: E402
import judge  # noqa: E402

TASKS = "ABCD"
TOOLS = ("gcc", "clang")
SOURCES = ("hand", "full", "edit", "numbered")
MODES = (
    "control",
    "cpp",
    "rust",
    "goose",
    *("c11-" + k for k in SOURCES),
    *("llvm-" + k for k in SOURCES),
)
REF = HERE.parents[1] / "indent" / "ref.c"
CLI = HERE.parents[2] / "nova01.py"
FIELDS = (
    "cc task mode code_ms link_ms size symbol_bytes position sha source_sha".split()
)


def inputs():
    data = json.loads((HERE.parent / "sessions.json").read_text())
    out = {(t, "hand"): (HERE / (t + ".nova")).read_text() for t in TASKS}
    for k, (rep, t, style) in desk.seats().items():
        if rep == 1:
            out[t, style] = desk.restore(t, style, data[k][-1]["body"])
    assert len(out) == 16
    return out


def modes(b4):
    return MODES + tuple("b4-" + k for k in SOURCES) if b4 else MODES


def matrix(b4=False):
    return [(cc, t, m) for cc in TOOLS for t in TASKS for m in modes(b4)]


def key(cc, t, mode):
    return "-".join((cc, t, mode))


def build(root, cc, t, mode, docs, shared):
    p = root / key(cc, t, mode)
    p.mkdir()

    def run(*cmd):
        sp.run(cmd, cwd=p, timeout=60, check=True)

    tag = f"-DTASK={TASKS.index(t) + 1}"
    flags = ["-O3", "-fPIC"]
    obj = p / "work.o"
    src = ""
    if mode.startswith(("c11-", "llvm-", "b4-")):
        src = docs[t, mode.split("-")[1]]
        (p / "work.nova").write_text(src)
    if mode == "goose":
        src = (HERE / (t + ".goose")).read_text()
        (p / "work.goose").write_text(src)
    if mode in ("control", "cpp", "rust"):
        src = {"control": REF, "cpp": HERE / "work.cpp", "rust": HERE / "work.rs"}[
            mode
        ].read_text()
    start = time.perf_counter_ns()
    if (t, mode) in shared:
        obj, code = shared[t, mode]
    else:
        if mode == "control":
            run(cc, *flags, "-std=c11", tag, "-Dref=fn_apply", "-c", REF, "-o", obj)
        elif mode == "cpp":
            cxx = {"gcc": "g++", "clang": "clang++"}[cc]
            run(cxx, *flags, "-std=c++20", tag, "-c", HERE / "work.cpp", "-o", obj)
        elif mode == "rust":
            run(
                "rustc",
                "--edition=2021",
                "--crate-type=lib",
                "--emit=obj",
                "-Copt-level=3",
                "-Cpanic=abort",
                "-Crelocation-model=pic",
                "--cfg",
                t,
                HERE / "work.rs",
                "-o",
                obj,
            )
        elif mode == "goose":
            run(
                "goose",
                "--standalone",
                "--header",
                "go.h",
                "-o",
                "work.c",
                "work.goose",
            )
            run(cc, *flags, "-std=gnu11", "-c", "work.c", "-o", obj)
        elif mode.startswith("b4-"):
            with (
                (p / "work.nova").open("rb") as src_in,
                (p / "work.c").open("wb") as out,
            ):
                sp.run(
                    [root / "emit"],
                    cwd=p,
                    stdin=src_in,
                    stdout=out,
                    check=True,
                    timeout=60,
                )
            run(
                cc,
                *flags,
                "-std=c11",
                "-include",
                root / "preamble.h",
                "-c",
                "work.c",
                "-o",
                obj,
            )
        elif mode.startswith("llvm-"):
            run(
                sys.executable,
                "-S",
                CLI,
                "--library",
                "--backend",
                "llvm",
                "--object",
                "work.nova",
                "-o",
                obj,
            )
        else:
            assert mode.startswith("c11-")
            run(
                sys.executable,
                "-S",
                CLI,
                "--library",
                "--emit-c",
                "work.nova",
                "-o",
                "work.c",
            )
            run(cc, *flags, "-std=c11", "-c", "work.c", "-o", obj)
        code = time.perf_counter_ns() - start
        if mode == "rust" or mode.startswith("llvm-"):
            shared[t, mode] = obj, code
    t0 = time.perf_counter_ns()
    run(
        cc,
        *flags,
        "-std=c11",
        tag,
        "-I",
        p,
        *(["-DGOOSE"] if mode == "goose" else []),
        HERE / "paired.c",
        REF,
        obj,
        "-lm",
        "-ldl",
        "-lpthread",
        "-o",
        "app",
    )
    link = time.perf_counter_ns() - t0
    exe = p / "app"
    got = sp.check_output([exe], cwd=p, timeout=15)
    assert got == judge.expected(t), (cc, t, mode, len(got))
    symbol = "apply" if mode == "goose" else "fn_apply"
    syms = sp.check_output(["nm", "-S", exe], text=True)
    (entry,) = [s.split() for s in syms.splitlines() if s.endswith(" T " + symbol)]
    dis = sp.check_output(["objdump", "-d", exe], text=True)
    for name in ("sample_c", "sample_other"):
        match = re.search("<" + name + r">:\n(.*?)\n\n", dis, re.S)
        assert match and re.search(r"callq?\s+\*", match[1]), (cc, t, mode, name)
    data = exe.read_bytes()
    return [
        cc,
        t,
        mode,
        code / 1e6,
        link / 1e6,
        len(data),
        int(entry[1], 16),
        entry[0],
        sha256(data).hexdigest(),
        sha256(src.encode()).hexdigest(),
    ]


def prepare(root, path, b4=False):
    docs = inputs()
    shared = {}
    seen = {}
    with path.open("x") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(FIELDS)
        for cc, t, m in matrix(b4):
            row = build(root, cc, t, m, docs, shared)
            exe = root / key(cc, t, m) / "app"
            k = (cc, t, row[-2])
            if k in seen:
                assert exe.read_bytes() == seen[k].read_bytes()
            else:
                seen[k] = exe
            w.writerow(row)
            print(cc, t, m, row[5], row[6], row[7], row[8][:9], flush=True)
    print("verified", len(matrix(b4)), "unique", len(seen), flush=True)
    return seen


if __name__ == "__main__":
    if not __debug__:
        sys.exit("use Python without -O")
    root = Path(sys.argv[1]).resolve()
    root.mkdir()
    prepare(root, root / "build.csv")
