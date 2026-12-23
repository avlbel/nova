"""B1 native comparison. All languages produce the full token stream."""

import argparse
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import verify as v

SRC = v.HERE / "native"
VARIANTS = (
    "c",
    "nova",
    "ir",
    "cpp",
    "rust",
    "goose",
    "go",
    "c-clang",
    "nova-clang",
    "ir-clang",
)
SEED = 2231
MIB = 1 << 20


def documents():
    cases = list(v.corpus())
    corpus = "\n".join(s for _, s in cases[:88])
    yield "short", "fn twice(x: i32) -> i32 { return x + x }\n"
    yield "self", dict(cases)["lexer.nova"]
    yield "repo", corpus
    for name, part in (
        ("long", corpus + "\n"),
        ("comments", "// Текст с emoji 👩‍🔬 и табуляцией\t🙂\r\n"),
        ("quotes", '"пример\\"🙂\\\\text" "" != "abc"\n'),
        ("dense", "[](+!*/-<>,:?)\n"),
        ("broken", '\\"'),
    ):
        size = MIB if name == "long" else MIB // 4
        yield (
            name,
            ('"' if name == "broken" else "")
            + part * ((size - 1) // len(part.encode()) + 1),
        )


def compile_driver(root, name, source):
    out = root / (name + ".o")
    sp.run(["gcc", *v.FLAGS, "-c", source, "-o", out], check=True)
    return out


def baseline(key):
    return "c-clang" if key.endswith("-clang") else "c"


def build(root, key, driver):
    folder = root / key
    folder.mkdir(exist_ok=True)
    exe = folder / "run"
    cc = "clang" if key.endswith("-clang") else "gcc"
    variant = key.split("-")[0]

    def run(*cmd):
        sp.run(cmd, check=True)

    start = perf_counter_ns()
    if variant in ("nova", "ir"):
        flags = ["--opt-ir"] if variant == "ir" else []
        run(
            sys.executable,
            "-S",
            v.HERE.parent / "nova01.py",
            "--library",
            "--emit-c",
            *flags,
            v.HERE / "lexer.nova",
            "-o",
            folder / "lexer.c",
        )
        run(cc, *v.FLAGS, "-I", folder, v.HERE / "bridge.c", driver, "-o", exe)
    elif variant == "c":
        run(cc, *v.FLAGS, SRC / "manual.c", driver, "-o", exe)
    elif variant == "cpp":
        run("g++", "-std=c++20", "-O2", "-fPIC", SRC / "lexer.cpp", driver, "-o", exe)
    elif variant == "goose":
        run(
            "goose",
            "--standalone",
            "--header",
            folder / "gs.h",
            "-o",
            folder / "gs.c",
            SRC / "lexer.goose",
        )
        run(
            cc,
            "-std=gnu11",
            "-O2",
            "-fPIC",
            "-I",
            folder,
            folder / "gs.c",
            SRC / "goose_bridge.c",
            driver,
            "-pthread",
            "-lm",
            "-ldl",
            "-o",
            exe,
        )
    elif variant in ("rust", "go"):
        lib = folder / "lexer.a"
        if variant == "go":
            run("go", "build", "-buildmode=c-archive", "-o", lib, SRC / "lexer.go")
        else:
            run(
                "rustc",
                "--edition=2021",
                "-Copt-level=2",
                "-Cpanic=abort",
                "--crate-type=staticlib",
                SRC / "lexer.rs",
                "-o",
                lib,
            )
        run(cc, driver, lib, "-lm", "-ldl", "-pthread", "-o", exe)
    else:
        raise ValueError(key)
    elapsed = perf_counter_ns() - start
    return exe, elapsed


def check(root, variants, length, count, seed):
    driver = compile_driver(root, "probe", v.HERE / "probe.c")
    audit = v.Audit({key: build(root, key, driver)[0] for key in variants})
    audit.compare((s for _, s in v.corpus()), parse_all=True, capacity=True)
    audit.compare(v.special(), parse_all=True, capacity=True)
    audit.compare((s for _, s in documents()))
    audit.report()
    audit.compare(v.short(length))
    audit.compare(v.fuzz(count, seed))
    audit.report()


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    p.add_argument("--length", type=int, default=3)
    p.add_argument("--random", type=int, default=3000)
    p.add_argument("--seed", type=int, default=2230)
    p.add_argument("--only", nargs="+", choices=VARIANTS, default=VARIANTS)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), a.only, a.length, a.random, a.seed)


if __name__ == "__main__":
    main()
