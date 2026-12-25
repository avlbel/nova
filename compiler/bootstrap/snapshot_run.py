"""Compile programs via each CLI, then execute each verified C translation."""

from collections import Counter
from hashlib import sha256
from itertools import product
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
import sys
import tempfile

import snapshot_cli as cli
from snapshot_programs import programs
from verify import SAN

TRAPS = dict(store3="12:5", store4="12:5", store5="11:18", store6="11:5",
             space="10:9", key="10:1", stale="11:1", occupied="10:1")


def emit(folder, env, source, ir):
    (folder / "main.nova").write_text(source)
    cmd = [sys.executable, "-S", "nova01.py", "--emit-c", "main.nova"]
    if ir:
        cmd.append("--opt-ir")
    p = sp.run(cmd, env=env, cwd=folder, capture_output=True, timeout=60)
    assert p.returncode == 0 and not p.stderr and p.stdout, (cmd, p.stderr[-500:])
    return p.stdout


def execute(root, src, cc, static, san):
    opts = ["-std=c11", "-O2", "-pedantic-errors", "-DNOVA_CAP=8"]
    if static:
        opts.append("-DNOVA_STATIC_STACKS")
    if san:
        opts.extend([*SAN, "-no-pie"])
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            opts.extend(["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]])
    sp.run([cc, *opts, "-x", "c", "-", "-o", "app"], input=src, cwd=root, timeout=60, check=True)
    if san:
        data = (root / "app").read_bytes()
        assert b"__asan_" in data and b"__ubsan_" in data
    result = sp.run(["./app"], cwd=root, timeout=10, capture_output=True)
    return result.returncode, result.stdout, result.stderr


def run(root, *, install=cli.install, extra=(), traps=None):
    locations = {**TRAPS, **(traps or {})}
    envs = install(root, cli.KEYS)
    hits, digest = Counter(), sha256()
    for name, source, why in (*programs(), *extra):
        assert bool(why) == (name in locations)
        err = f"{locations[name]}: Nova trap: {why}\n".encode() if why else b""
        expected = (-signal.SIGABRT if why else 0, b"", err)
        for ir in (False, True):
            codes = [emit(root / key, env, source, ir) for key, env in envs.items()]
            hits["emitted"] += len(codes)
            assert len(set(codes)) == 1, (name, ir)
            digest.update(sha256(codes[0]).digest())
            for options in product(("gcc", "clang"), (False, True), (False, True)):
                actual = execute(root, codes[0], *options)
                assert actual == expected, (name, ir, options, expected, actual)
                hits["trap" if why else "ok"] += 1
        print(name, err.decode().strip() or "ok", flush=True)
    failures = 16 * len(locations)
    assert hits == {"emitted": 150 + 10 * len(extra),
                    "ok": 240 + 16 * len(extra) - failures, "trap": failures}
    print(dict(sorted(hits.items())), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
