"""A6. Whole-program checks and paired measurements for the two installed kits."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from judge import data, trial
from measure import BASES, FLAGS, HERE, clients, digest, manual, run, series
from inputs import TASKS
from model import cases, expected, long_cases

PORTS = HERE / "ports"
OTHERS = ("cpp", "rust", "goose6", "goose8", "safe", "fast", "blood", "go")
SEEDS = (31112, 31113)


def identities():
    return ([(task, name) for task in TASKS for name in (*BASES, *OTHERS)] +
            list(clients()) + [(name, mode) for name in "WR" for mode in ("nova", "owner")])


def verified_builds():
    rows = (HERE / "verified.jsonl").read_text().splitlines()
    samples = [json.loads(row) for row in rows]
    assert len(samples) == 70 and all(r["count"] == 358 for r in samples)
    hashes = {(r["task"], r["variant"]): r["sha256"] for r in samples}
    assert set(hashes) == set(identities())
    return hashes


def versions():
    result = {}
    for alias in ("GOOSE6", "GOOSE8", "rustc", "g++", "zig", "blood", "go"):
        program = os.environ[alias] if alias.startswith("GOOSE") else alias
        exe = Path(shutil.which(program)).resolve()
        arg = "version" if alias in ("go", "zig") else "--version"
        p = sp.run([exe, arg], capture_output=True, check=True, timeout=30)
        version = (p.stdout + p.stderr).decode().splitlines()[0]
        if alias.startswith("GOOSE"):
            assert exe.name == "goose" and version.startswith("goose v2026." + alias[-1] + " ")
        result[alias] = dict(version=version, sha256=digest(exe.read_bytes()))
    result["GOMAXPROCS"] = os.environ.get("GOMAXPROCS")
    assert result["GOMAXPROCS"] == "2"
    return result


def foreign(task, tag, exe, work):
    language = {"cpp": "other", "rust": "other", "safe": "zig", "fast": "zig",
                "goose6": "goose", "goose8": "goose"}.get(tag, tag)
    env = dict(os.environ, CC="gcc", SAN="0")
    flags, extra = [], []
    if language == "goose":
        path = Path(env[tag.upper()]).absolute()
        env["PATH"] = str(path.parent) + os.pathsep + env["PATH"]
        flags = ["-DGOOSE"]
    if language in ("goose", "blood"):
        extra = ["-lm", "-ldl", "-pthread"]
    if language == "other":
        env["LANG_IMPL"] = tag
        if tag == "rust":
            extra = ["-Wl,--gc-sections"]
    if language == "zig":
        env["ZIG_MODE"] = "ReleaseSafe" if tag == "safe" else "ReleaseFast"
    index = str(TASKS.index(task) + 1)
    if language != "go":
        run(["gcc", *FLAGS, *flags, "-c", HERE / "host.c", "-o", work / "host.o"])
    run(["bash", PORTS / language / "build.sh", index, work], env=env)
    if language == "go":
        (work / "program").rename(exe)
    else:
        run(["g++" if tag == "cpp" else "gcc", work / "host.o", work / "ready.o",
             *extra, "-o", exe])


def compiler(nova, stream):
    sources = clients()

    def make(task, tag, exe):
        if tag in BASES:
            manual(task, tag, exe)
        elif tag in OTHERS:
            with TemporaryDirectory(dir=exe.parent) as scratch:
                foreign(task, tag, exe, Path(scratch))
        else:
            tool = [nova, "--stream"] if tag == "nova" else [stream]
            if task in "WR":
                src = HERE.parent / ("wc.nova" if task == "W" else "crlf.nova")
            else:
                src = sources[task, tag]
            assert not run([*tool, "-o", exe, src])

    return make


def a1(exe, task):
    name = "wc" if task == "W" else "crlf"
    for examples in (cases(), long_cases()):
        for _, payload in examples:
            assert run([exe], input=payload) == expected(name, payload)
    with open("/dev/full", "wb", buffering=0) as sink:
        proc = sp.run([exe], input=b"abc", stdout=sink, stderr=sp.PIPE, timeout=10)
        assert proc.returncode == 1 and proc.stderr == b"Nova stream: write failed\n"


def verify(root, make):
    for task in TASKS:
        examples = list(data(task, True))
        for name, tag in identities():
            if name != task:
                continue
            with TemporaryDirectory(dir=root) as work:
                first, second = Path(work) / "p", Path(work) / "q"
                make(task, tag, first)
                result = trial(first, examples, all_inputs=True)
                assert result == 358, (task, tag, result)
                if task in "WR" and tag in ("nova", "owner"):
                    a1(first, task)
                make(task, tag, second)
                assert first.read_bytes() == second.read_bytes(), (task, tag, "different ELF")
                print(json.dumps(dict(task=task, variant=tag, count=result,
                                      sha256=digest(first.read_bytes())), sort_keys=True), flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("nova", type=Path)
    parser.add_argument("stream", type=Path)
    parser.add_argument("--time", type=Path, help="new directory, only after preflight")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    tools = versions()
    make = compiler(args.nova.absolute(), args.stream.absolute())
    with TemporaryDirectory() as work:
        root = Path(work)
        if args.time is None:
            verify(root, make)
        else:
            families = {tag: tag for _, tag in identities()}
            families.update({tag: "client" for _, tag in clients()})
            series(root, args.time, identities(), make, seeds=SEEDS, extra=tools,
                   families=families, verified=verified_builds())


if __name__ == "__main__":
    main()
