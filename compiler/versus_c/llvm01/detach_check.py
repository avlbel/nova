"""Cross two trusted compiler checkouts, comparing contracts, graphs and files."""

import argparse
from collections import Counter
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
COMPILER = HERE.parents[1]
PYTHON = Path(sys.executable).absolute()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sources(revision=None):
    from owner_cases import cases

    if revision is None:
        files = sp.check_output(
            ["git", "ls-files", "-z", "--", "*.nova"], text=True, cwd=COMPILER
        )
    else:
        files = sp.check_output(
            [
                "git",
                "ls-tree",
                "-r",
                "--full-tree",
                "--name-only",
                "-z",
                revision + ":compiler",
            ],
            text=True,
            cwd=COMPILER,
        )
    for path in sorted(f for f in files.split("\0") if f.endswith(".nova")):
        text = (
            (COMPILER / path).read_text()
            if revision is None
            else sp.check_output(
                ["git", "show", revision + ":compiler/" + path],
                text=True,
                cwd=COMPILER,
            )
        )
        for library in (False, True):
            yield path, library, text
    for c in cases():
        yield c.label, False, c.source
    for i, bad in enumerate(
        (
            "struct A {x:Missing}",
            "struct A {x:A}",
            "struct A {b:B}\nstruct B {a:A}",
            "struct A {x:Array<usize>}",
            "struct A {x:&usize}",
            "struct A {x:String}",
            "struct A {x:Missing}\nfn f()->usize{return unknown}",
            "fn f()->usize{return f()}",
            "fn f()->usize{return g()} fn g()->usize{return f()}",
            "fn f(){var x = missing\nlet y = also_missing}",
            "fn f()->usize{if true{return 1}}",
            "fn f()->usize{return true}",
            "fn f(a:&Array<usize>){a[0]=42}",
            "fn f(){var a=Array<usize>()\nlet b=a\na.push(0)}",
            "fn f()->&Array<usize>{var a=Array<usize>()\nreturn &a}",
        )
    ):
        yield f"error-{i}", True, bad


def result(f):
    from syntax01 import Error

    try:
        return ["ok", f()]
    except Error as e:
        return ["error", str(e)]


def graphs(gs):
    return [
        (
            name,
            g.result,
            [asdict(v) for v in g.ops],
            g.regions,
            g.lifetimes,
            dict(g.uses),
            g.f.comp.info[name],
        )
        for name, g in gs.items()
    ]


def snapshot(root):
    # Launch separately for each checkout to isolate imports and compiler state.
    sys.path[:0] = [str(root), str(root / "versus_c/llvm01")]
    import ir01
    from nova01 import Compiler
    from versus_c.llvm01 import scalar, owner

    assert Path(ir01.__file__).resolve().parent == root
    for name, lib, text in sources():

        def c():
            comp = Compiler(text)
            return sha(comp.build(lib).encode()), comp.info

        def optimized():
            comp, gs = ir01.optimize(text, compact=True, library=lib)
            return graphs(gs), sha(comp.build(lib).encode()), comp.info

        control = result(optimized)
        if hasattr(ir01, "checked_graphs"):
            direct = result(lambda: graphs(ir01.checked_graphs(text, library=lib)))
            want = ["ok", control[1][0]] if control[0] == "ok" else control
            assert direct == want, (name, lib, direct[0], want[0])
        code = {}
        for label, fn in (
            ("scalar", lambda: scalar.lower(text, library=lib)),
            ("owner", lambda: owner.lower(text)),
        ):
            if lib and label == "owner":
                continue
            try:
                code[label] = result(lambda: sha(fn().encode()))
            except scalar.Unsupported as e:
                code[label] = ["unsupported", str(e)]
        record = [name, lib, sha(text.encode()), result(c), control, code]
        print(json.dumps(record, sort_keys=True))


def compare(base):
    def run(root):
        data = sp.check_output(
            [PYTHON, "-BS", __file__, "--snapshot", root],
            env=dict(os.environ, PYTHONHASHSEED="0"),
        )
        return data.splitlines()

    new = run(COMPILER)
    previous = run(base)
    totals = Counter()
    for a, b in zip(previous, new, strict=True):
        name, lib, _, c, control, code = json.loads(a)
        assert a == b, (name, lib, sha(a), sha(b))
        totals["C-" + c[0]] += 1
        totals["IR-" + control[0]] += 1
        for k, v in code.items():
            totals[k + "-" + v[0]] += 1
    print("equal", len(new), dict(totals), sha(b"\n".join(new)))


def without_headers():
    from verify import minimal

    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        root = tmp / "compiler"
        pilot = root / "versus_c/llvm01"
        pilot.mkdir(parents=True)
        (root / "llvm_backend01").mkdir()
        for folder in (COMPILER, COMPILER / "llvm_backend01", HERE.parent, HERE):
            for p in folder.glob("*.py"):
                shutil.copyfile(p, root / p.relative_to(COMPILER))
        assert not list(root.rglob("*.h"))
        src, out, log = tmp / "input.nova", tmp / "app", tmp / "trace"
        env = minimal(os.environ["NOVA_LLVM_LIB"])
        cases = [
            ("owner.nova", ["--array-stack"]),
            ("steps.nova", []),
            ("probe.nova", ["--library", "--object", "--multiple"]),
            ("write.nova", ["--library", "--object", "--write", "--fixed-fields"]),
            (
                "borrow.nova",
                ["--library", "--object", "--borrow", "--remainder", "mask"],
            ),
        ]
        for name, flags in cases + [(None, ["--array-stack"])]:
            src.write_text(
                (HERE / name).read_text() if name else "fn main()->i32{return bad}"
            )
            out.write_bytes(b"keep")
            cmd = [PYTHON, "-BS", pilot / "build.py", *flags, src, "-o", out]
            p = sp.run(
                [
                    "/usr/bin/strace",
                    "-f",
                    "-qq",
                    "-s",
                    "4096",
                    "-o",
                    log,
                    "-e",
                    "trace=%file",
                    *cmd,
                ],
                cwd=tmp,
                env=env,
                capture_output=True,
                timeout=20,
            )
            raw = log.read_text()
            assert not re.search(r'\.h"', raw) and "detached" not in raw
            calls = re.findall(r'execve\("([^"]+)"', raw)
            expected = [str(PYTHON)]
            if name and "--object" not in flags:
                expected.append(env["LLD"])
            assert calls == expected and "execveat(" not in raw, calls
            if name:
                assert not p.returncode and not p.stdout and not p.stderr, (
                    name,
                    p.stderr,
                )
                ref = tmp / "ref"
                sp.run(
                    [PYTHON, "-BS", HERE / "build.py", *flags, src, "-o", ref],
                    check=True,
                    env=env,
                )
                assert out.read_bytes() == ref.read_bytes()
                if "--object" not in flags:
                    sp.run([out], check=True, env={"PATH": ""}, timeout=10)
            else:
                assert p.returncode == 1 and b"unknown variable bad" in p.stderr, p
                assert out.read_bytes() == b"keep"
        print("without headers", len(cases), "builds and rejection")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path)
    parser.add_argument("--snapshot", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.snapshot:
        snapshot(args.snapshot.resolve())
    else:
        if args.base:
            compare(args.base.resolve())
        without_headers()
