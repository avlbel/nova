"""Exercise the Zed queue on frozen inputs. Discard the driver's timing prefix."""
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

HERE = Path(__file__).resolve().parent
FLAGS = ["-std=c11", "-O3", "-march=native"]


def source(block):
    selector, mult = config("Q", block)
    raw = (HERE / "queue.zed").read_text()
    assert raw.count("SELECTOR") == 3 and raw.count("MULT") == 1
    return raw.replace("SELECTOR", str(selector)).replace("MULT", str(mult))


def compile_queue(work, block):
    def run(*cmd):
        p = sp.run(cmd, cwd=work, env=dict(os.environ, HOME=str(work), TMPDIR=str(work)),
                   capture_output=True, timeout=60)
        if p.returncode:
            raise RuntimeError(cmd, p.returncode, p.stdout, p.stderr)

    (work / "queue.zed").write_text(source(block))
    for src in (HERE/"queue_adapter.c", TRIAL/"driver.c", HERE/"rss.c", HERE/"tag.c"):
        shutil.copyfile(src, work/src.name)
    run("zedc", "check", "queue.zed")
    run("zedc", "build", "--c-library", "--opt", "release", "queue.zed", "-o", "libtmp.a")
    abi = json.loads((work / "queue.abi.json").read_text())
    assert abi["version"] == "0.9.0" and not abi["uses_arena"]
    run("gcc", *FLAGS, "-c", "queue_adapter.c", "-o", "adapter.o")
    run("gcc", *FLAGS, "-c", "driver.c", "-o", "driver.o")
    run("gcc", "driver.o", "adapter.o", "libtmp.a", "-o", "check", "-lm", "-ldl", "-pthread")
    run("gcc", "-std=c11", "-O2", "rss.c", "-o", "rss")
    run("gcc", *FLAGS, "tag.c", "adapter.o", "-o", "tag")
    assert sp.run([work/"tag"], cwd=work, capture_output=True).returncode == -signal.SIGABRT
    return abi["abi_hash"]


def verify(work, data, expected):
    p = sp.run([work / "rss"], cwd=work, input=data, capture_output=True, timeout=70)
    assert p.returncode == 0 and not p.stderr, (p.returncode, p.stderr[:300])
    assert p.stdout[8:] == expected
    return int((work / "rss-kib").read_text())


def repeated(block):
    rows = [(0, 0, 4096), (64, 2147483646, 4096), (99, 17, 7), (100, 19, 1)]
    results = [queue(*row, block)[0] for row in rows]
    n = 256
    inp = array('Q', [len(rows)*n, len(rows)*n*3] + [e for row in rows for e in row]*n)
    return inp.tobytes(), array('Q', results*n).tobytes()


def examine(folder, block):
    with TemporaryDirectory() as where:
        work = Path(where)
        abi = compile_queue(work, block)
        checks = {}
        for part in PARTS["Q"]:
            path, expected = read(folder, "Q", part, block)
            checks[part] = verify(work, path.read_bytes(), expected)
        checks["repeat"] = verify(work, *repeated(block))
        return dict(block=block, abi=abi, sha=digest((work/"check").read_bytes()),
                    size=(work/"check").stat().st_size, peaks_kib=checks)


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
    from truth import queue
    from vectors import read, PARTS, REVISIONS
    for block in args.versions or REVISIONS:
        print(json.dumps(examine(args.folder, block), sort_keys=True), flush=True)
