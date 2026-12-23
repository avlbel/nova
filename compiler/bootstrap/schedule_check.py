"""Verify the full private compiler, including depths beyond Python's visit()."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import chain
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

import bind_samples
from bind_ref import Reference, Outside
import bind_use
import host
import order_check
import order_ref
import order_use
import tree_host
import verify as v


class Clients:
    ask = bind_use.Trial.ask
    close = bind_use.Trial.close

    def __init__(self):
        self.children = []


def compare(folders, count):
    trial = Clients()
    stats = Counter()
    fingerprint = sha256()
    sources = chain(
        [order_check.program()],
        (s for _, s in v.corpus()),
        order_ref.tricky(),
        order_ref.exhaustive(),
        bind_samples.directed(),
        bind_use.more(),
        bind_samples.generated(count, 2531),
        order_use.errors(order_ref.generated(count, 2539)),
    )
    try:
        for folder in folders:
            shutil.copyfile(v.HERE / "bind_child.py", folder / "child.py")
            trial.children.append(
                sp.Popen(
                    [sys.executable, "-S", "child.py", "normal"],
                    cwd=folder,
                    stdin=sp.PIPE,
                    stdout=sp.PIPE,
                    text=True,
                    env=dict(os.environ, PYTHONHASHSEED="0"),
                )
            )
        for s in sources:
            try:
                Reference(s)
            except Outside:
                stats["outside"] += 1
                continue
            except v.Error:
                pass
            a, b, c = trial.ask(s, None)
            assert a == b == c, (s[:180], a, b, c)
            fingerprint.update(json.dumps([s, a]).encode() + b"\n")
            stats["checked"] += 1
            for i, out in enumerate(a):
                stats[("ir_" if i else "") + out[0]] += 1
    finally:
        trial.close()
    print("compare", dict(stats), fingerprint.hexdigest(), flush=True)


def value_chain(n, loop):
    return (
        "".join(f"fn job{i}() -> i32 {{ return job{i + 1}() }}\n" for i in range(n - 1))
        + f"fn job{n - 1}() -> i32 {{ return "
        + (f"job{n // 2}()" if loop else "42")
        + " }\n"
    )


def depth(root, folders, n, loop, ir):
    src = root / "deep.nova"
    src.write_text(value_chain(n, loop))
    expected = None
    outcomes = []
    for key, folder in zip(("python", "gcc", "clang"), folders, strict=True):
        flags = ["--opt-ir"] if ir else []
        run = sp.run(
            [
                sys.executable,
                "-S",
                folder / "nova01.py",
                "--library",
                "--emit-c",
                *flags,
                "--diagnostics",
                "json",
                src,
            ],
            capture_output=True,
            timeout=90,
        )
        if (
            key == "python"
            and n > 1000
            and b"maximum recursion depth exceeded" in run.stderr
        ):
            assert run.returncode and not run.stdout
            outcomes.append("RecursionError")
            continue
        if loop:
            assert run.returncode == 1 and not run.stdout, run.stderr[:200]
            diag = json.loads(run.stderr)
            assert diag["code"] == "E_CYCLE" and diag["pos"] == f"job{n // 2}", diag
            outcomes.append(diag["pos"])
        else:
            assert run.returncode == 0 and not run.stderr, run.stderr[:200]
            assert run.stdout.count(b"int32_t fn_job") == n
            outcomes.append(sha256(run.stdout).hexdigest())
            if key != "python":
                exe = root / "program"
                client = b"\nint main(void) { return fn_job0() == 42 ? 0 : 1; }\n"
                sp.run(
                    [key, "-std=c11", "-O0", "-x", "c", "-", "-o", exe],
                    input=run.stdout + client,
                    check=True,
                    timeout=90,
                )
                sp.run([exe], check=True, timeout=15)
        result = (run.returncode, run.stdout, run.stderr)
        if expected is not None:
            assert expected == result
        expected = result
    print("depth", n, loop, ir, outcomes, flush=True)


def partial(root, folders):
    # Recovery after a missing callee needs a different, filtered graph.
    src = root / "unknown.nova"
    for suffix in ("", "fn later() { later() }"):
        src.write_text(
            "fn missing() { nope() }\nfn user() { missing() }\n"
            "fn safe(x:i32) -> i32 { return x }\n" + suffix
        )
        for focus in ([], ["--focus", "user"], ["--focus", "safe"]):
            expected = None
            for folder in folders:
                p = sp.run(
                    [
                        sys.executable,
                        "-S",
                        folder / "nova01.py",
                        "--library",
                        "--inspect",
                        "--partial",
                        *focus,
                        "--diagnostics",
                        "json",
                        src,
                    ],
                    capture_output=True,
                    timeout=30,
                )
                assert p.returncode == 1 and json.loads(p.stderr)["code"] == "E_UNKNOWN"
                if suffix:
                    assert not p.stdout
                else:
                    value = json.loads(p.stdout)
                    assert value["status"] == "unknown"
                    assert set(value["checked"]) == (
                        set() if "user" in focus else {"safe"}
                    )
                    assert set(value["unknown"]) == (
                        set() if "safe" in focus else {"user", "missing"}
                    )
                reply = p.stdout, p.stderr
                assert expected is None or expected == reply
                expected = reply
    print("partial ok", flush=True)


def controls(folder):
    sp.run(
        [
            sys.executable,
            "-S",
            "-c",
            """
import tree_adapter as a
from compiler01 import Compiler
def unavailable(*args):
    raise AssertionError("ordinary check still uses recursive visit")
Compiler.visit = unavailable
Compiler("fn caller(){callee()}\\nfn callee(){}").build(True)
s="fn x(a:i32) -> i32 {return a}"
p=a.Parser(s).parse()
assert p.events == [(1, "x"), (2, "x")]
assert p.bindings.identifier("1:28") == 4
old=a._native.parse
a._native.parse=lambda text: old(text)[:8]
try:
    a.Parser(s).parse()
except SystemExit:
    pass
else:
    raise AssertionError("accepted missing plan")
""",
        ],
        cwd=folder,
        check=True,
    )


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=2000)
    opt.add_argument("--smoke", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        folders = [root / name for name in ("python", "gcc", "clang")]
        host.build(folders[0], None)
        for folder in folders[1:]:
            tree_host.build(folder, folder.name, schedule=True)
            controls(folder)
        partial(root, folders)
        for n in [32] if args.smoke else [256, 2048]:
            for loop in (False, True):
                for ir in (False, True):
                    depth(root, folders, n, loop, ir)
        if not args.smoke:
            compare(folders, args.random)


if __name__ == "__main__":
    main()
