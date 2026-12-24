"""Exercise the actual private B4 commands, including their failure modes."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import guard_cases as cases
import guard_host
import guard_patch
import host
import whole_host

HERE = Path(__file__).resolve().parent
CHECK = ("--check",)
CC = ("gcc", "clang")
OLD = tuple("old-" + cc for cc in CC)
NEW = tuple("new-" + cc for cc in CC)
KEYS = ("python", *OLD, *NEW)


def execute(folder, flags=CHECK, env=None):
    cmd = [sys.executable, "-S", "nova01.py", "--library", *flags,
           "--diagnostics=json", "sample.nova"]
    start = perf_counter_ns()
    run = sp.run(cmd, env=env, cwd=folder, capture_output=True, timeout=60)
    ns = perf_counter_ns() - start
    out, err = run.stdout, run.stderr
    assert run.returncode in (0, 1), (cmd, folder, run.returncode, err[-600:])
    if run.returncode:
        assert not out and err.startswith(b'{"source":"sample.nova",'), (folder, err[:500])
        code = json.loads(err)["code"]
        assert code.startswith("E_")
    else:
        assert not err and (bool(out) == ("--check" not in flags)), (cmd, err[:500])
        code = "ok"
    return ns, (code, run.returncode, out, err)


def signature(reply):
    code, status, out, err = reply
    h = sha256()
    for data in (code.encode(), bytes([status]), out, err):
        h.update(len(data).to_bytes(8, "little"))
        h.update(data)
    return h.hexdigest()


def install(root, keys, sanitize=False):
    envs = {}
    for key in keys:
        folder = root / key
        envs[key] = dict(os.environ, PYTHONHASHSEED="0")
        if key == "python":
            host.build(folder, None)
            continue
        variant, cc = key.split("-")
        module = guard_host if variant == "new" else whole_host
        module.build(folder, cc, sanitize)
        if sanitize:
            envs[key].update(host.instrument(cc))
            envs[key]["PYTHONHASHSEED"] = "0"
            lib, = folder.glob("_nova_parse*.so")
            assert b"__asan_" in lib.read_bytes() and b"__ubsan_" in lib.read_bytes()
        parser = (folder / "parser.c").read_bytes()
        assert (b"fn_bind_guard(" in parser) == (variant == "new")
        print("parser", key, len(parser), sha256(parser).hexdigest(), flush=True)
    for name in ("bootstrap.c", "definitions.c", "parser.c"):
        for group in ((NEW, OLD) if name == "parser.c" else (NEW + OLD,)):
            assert len({(root / key / name).read_bytes() for key in group if key in keys}) <= 1
    return envs


def controls(root):
    folder = root / NEW[0]
    cli = folder / "nova01.py"
    previous = cli.read_bytes()
    try:
        guard_host.build(folder)
    except FileExistsError:
        assert cli.read_bytes() == previous
    else:
        raise AssertionError("existing folder")
    for action, arg in ((guard_patch.extend, ""), (guard_patch.extend, guard_patch.ANCHOR * 2),
                        (guard_patch.consumer, HERE.parent), (guard_patch.consumer, folder)):
        try:
            action(arg)
        except ValueError:
            continue
        raise AssertionError(action)


def check(root, smoke, sanitize):
    old = () if smoke else OLD
    new = NEW[:1] if smoke else NEW
    envs = install(root, ("python", *old, *new), sanitize)
    controls(root)
    counts, digest = Counter(), sha256()

    def compare(name, source, flags=CHECK, *, before=False, outside=None):
        for key in envs:
            (root / key / "sample.nova").write_text(source)
        answers = {}
        for key, env in envs.items():
            reply = execute(root / key, flags, env)[1]
            answers[key] = reply
            digest.update(signature(reply).encode())
        ref = answers["python"]
        assert ref[0] != "E_B4"
        for key, reply in answers.items():
            if key != "python" and (outside is not None or (before and key in old)):
                assert reply[0] == "E_B4", (name, key, reply[0])
                if outside is not None:
                    # Postorder visits the inner initializer first. Only the new
                    # binder can skip a legal first term and reach the second.
                    token = "let y" if outside in (8, 9) or (outside >= 10 and key in new) else "let x"
                    pos = "8:" + str(source.splitlines()[7].index(token) + 1)
                    assert json.loads(reply[3])["pos"] == pos, (name, key, pos, reply)
            else:
                assert reply == ref, (name, key, flags, ref[0], reply[0], ref[3][:200], reply[3][:200])
        counts[ref[0]] += 1
        return ref[0]

    if not (smoke or sanitize):
        six = {}
        for row, source in cases.files():
            path = row["path"]
            was_rejected = path in cases.SIX
            assert compare(path, source, before=was_rejected) == row["compiler"]
            if was_rejected:
                six[path] = source
        assert sum(counts.values()) == 120
        print("corpus", dict(sorted(counts.items())), flush=True)
    else:
        six = {p: (HERE.parents[1] / p).read_text() for p in cases.SIX}
        for path, source in six.items():
            assert compare(path, source, before=True) == "ok"

    assert set(six) == set(cases.SIX)
    print("accepted", len(six), flush=True)
    if not smoke:
        for path in cases.SIX:
            focus = "main" if path == cases.SIX[0] else "run"
            for flags in (("--emit-c",), ("--emit-c", "--opt-ir"), ("--inspect",),
                          ("--inspect", "--partial", "--focus", focus)):
                assert compare(path, six[path], flags, before=True) == "ok"
            assert compare(path, six[path], ("--backend", "llvm", "--check"),
                           before=True) == "E_LLVM_SCOPE"
        print("modes", len(six), "C IR inspect focus, LLVM outside", flush=True)
    assert compare("empty", "") == "ok"
    if not smoke:
        directed = list(cases.directed())
        assert len(directed) == 24
        for i, source in enumerate(directed):
            compare(i, source, before=True)
        print("directed", len(directed), flush=True)
    outside = list(cases.excluded())
    assert len(outside) == 12
    for i, source in enumerate(outside):
        compare(i, source, outside=i)
    print("rejected", len(outside), flush=True)
    print("reference", dict(sorted(counts.items())), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.smoke, args.sanitize)
