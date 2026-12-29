"""One private static archive with a small callback library. Ignore the timer output."""
from argparse import ArgumentParser
from array import array
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from bridge import source, adapter

HERE = Path(__file__).resolve().parent
FLAGS = ["-std=c11", "-O3", "-march=native"]


def compile_wallet(work, block):
    def run(*cmd):
        p = sp.run(cmd, cwd=work, env=dict(os.environ, HOME=str(work), TMPDIR=str(work)),
                   capture_output=True, timeout=60)
        if p.returncode:
            raise RuntimeError(cmd, p.returncode, p.stdout, p.stderr)
        return p.stdout

    (work / "wallet.zed").write_text(source(*config("W", block)))
    (work / "adapter.c").write_text(adapter())
    for src in (HERE/"output.c", TRIAL/"driver.c", HERE/"rss.c"):
        shutil.copyfile(src, work/src.name)
    run("zedc", "check", "wallet.zed")
    run("zedc", "build", "--c-library", "--opt", "release", "wallet.zed", "-o", "libtmp.a")
    abi = json.loads((work / "wallet.abi.json").read_text())
    assert abi["version"] == "0.9.0" and not abi["uses_arena"]
    run("gcc", *FLAGS, "-c", "adapter.c", "-o", "adapter.o")
    run("gcc", *FLAGS, "-DWALLET", "-c", "driver.c", "-o", "driver.o")
    run("gcc", *FLAGS, "-shared", "-fPIC", "output.c", "-o", "libput.so")
    run("gcc", "driver.o", "adapter.o", "libtmp.a", "-o", "check", "-lm", "-ldl", "-pthread",
        "-Wl,-rpath,$ORIGIN")
    run("gcc", "-std=c11", "-O2", "rss.c", "-o", "rss")

    stub = (HERE / "reject.c").read_text()
    params = ", ".join(f"uint64_t x{i}" for i in range(128))
    words = ", ".join(f"x{i}" for i in range(128))
    (work / "reject.c").write_text(stub.replace("PARAMETERS", params).replace("WORDS", words))
    run("gcc", *FLAGS, "reject.c", "adapter.o", "output.c", "-o", "reject")
    run("./reject")
    for mode in "tscl":
        assert sp.run(["./reject", mode], cwd=work, capture_output=True).returncode == -signal.SIGABRT
    san = ["-O1", "-fno-omit-frame-pointer", "-fno-pie", "-fsanitize=address,undefined",
           "-fno-sanitize-recover=all"]
    for name in ("adapter","output"):
        obj = name+"_san.o"
        run("gcc", "-std=c11", *san, "-c", name+".c", "-o", obj)
        names = run("nm", "-u", obj)
        assert b"__asan_report_" in names and b"__ubsan_handle_" in names
    run("gcc", "-std=c11", *san, "-no-pie", "reject.c", "adapter_san.o", "output_san.o", "-o", "san")
    run("./san")
    return abi["abi_hash"]


def verify(work, data, expected):
    p = sp.run([work / "rss"], cwd=work, input=data, capture_output=True, timeout=70)
    assert p.returncode == 0 and not p.stderr, (p.returncode, p.stderr[:300])
    assert p.stdout[8:] == expected
    return int((work / "rss-kib").read_text())


def repeated(block):
    rows = [(0, ()), (10000, ((3, 10000), (0, 10000))*32),
            (10000, ((4, 10000), (1, 10000), (5, 0), (2, 10000))*16),
            (101, ((8, 100), (6, 0), (11, 99), (11, 1)))]
    inputs = []
    results = []
    for initial, events in rows:
        inputs.extend((initial, len(events)))
        for op, amount in events:
            inputs.extend((op, amount))
        results.extend(wallet(initial, events, block))
    n = 256
    inp = array('Q', [len(rows)*n, len(inputs)*n] + inputs*n)
    return inp.tobytes(), array('Q', results*n).tobytes()


def examine(folder, block):
    with TemporaryDirectory() as where:
        work = Path(where)
        abi = compile_wallet(work, block)
        checks = {}
        for part in PARTS["W"]:
            path, expected = read(folder, "W", part, block)
            checks[part] = verify(work, path.read_bytes(), expected)
        checks["repeat"] = verify(work, *repeated(block))
        return dict(block=block, abi=abi, sha=digest((work/"check").read_bytes()),
                    size=(work/"check").stat().st_size, peaks_kib=checks,
                    lib_sha=digest((work/"libput.so").read_bytes()),
                    lib_size=(work/"libput.so").stat().st_size)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("trial", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("versions", nargs="*", type=int)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    TRIAL = args.trial.resolve()
    sys.path.insert(0, str(TRIAL))
    from cards import config, digest
    from truth import wallet
    from vectors import read, PARTS, REVISIONS
    for block in args.versions or REVISIONS:
        print(json.dumps(examine(args.folder, block), sort_keys=True), flush=True)
