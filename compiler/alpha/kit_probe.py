"""Compare a relocated bin/nova with the stock CLI, using only trusted examples."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory


def run(cmd, cwd, env):
    p = sp.run(cmd, cwd=cwd, env=env, stdin=sp.DEVNULL, capture_output=True, timeout=60)
    if b"Traceback (most recent call last)" in p.stderr:
        raise AssertionError((cmd, p.stderr[-500:]))
    return p.returncode, p.stdout, p.stderr


def compare(label, actual, expected):
    for field, a, b in zip(("exit", "stdout", "stderr"), actual, expected, strict=True):
        if a != b:
            if field == "exit":
                raise AssertionError((label, field, a, b, actual[2][-350:]))
            i = next((j for j in range(min(len(a), len(b))) if a[j] != b[j]), min(len(a), len(b)))
            raise AssertionError((label, field, i, a[i:i+100], b[i:i+100]))


def restricted(root):
    # Keep the interpreter and common launcher utilities, without a C toolchain.
    tools = root / "no cc"
    tools.mkdir()
    (tools / "python3").symlink_to(sys.executable)
    for name in ("bash", "sh", "env", "dirname", "basename", "readlink", "realpath", "uname"):
        path = shutil.which(name)
        if path:
            (tools / name).symlink_to(Path(path).absolute())
    assert shutil.which("cc", path=str(tools)) is None
    return str(tools)


def check(executable, compiler, root):
    assert executable.parts[-2:] == ("bin", "nova")
    assert executable.is_file() and os.access(executable, os.X_OK)
    reference = [sys.executable, "-EBS", compiler / "nova01.py"]
    examples = compiler / "examples/v01"
    cwd = root / "working directory"
    project = cwd / "проект с пробелами"
    project.mkdir(parents=True)
    decoy = root / "other imports"
    decoy.mkdir()
    for folder in (decoy, cwd):
        for name in ("compiler01", "syntax01", "json", "argparse"):
            (folder / (name + ".py")).write_text("raise RuntimeError('wrong import root')\n")
        for name in ("runtime01", "strings01", "writer01", "stream01"):
            (folder / (name + ".h")).write_text("#error wrong resource root\n")
    env = dict(os.environ, HOME=str(root), TMPDIR=str(root), PYTHONPATH=str(decoy))
    limited = dict(env, PATH=restricted(root))
    count = Counter()

    def source(name, data):
        file = project / (name + " input.nova")
        if data is not None:
            file.write_bytes(data)
        return file.relative_to(cwd)

    inputs = {n: source(n, (examples / (n+".nova")).read_bytes())
              for n in ("compact", "choose", "scores", "stacks", "strings", "csv", "cycle", "entity")}
    # Only the copy is run. Leave any original installation and cached modules alone.
    stage = root / "stage"
    shutil.copytree(executable.parent.parent, stage, symlinks=True)
    launcher = [stage / "bin/nova"]

    def pair(src, *flags, status=0, settings=limited):
        args = [*flags, src]
        before = (cwd / src).read_bytes() if (cwd / src).exists() else None
        ref = run(reference + args, cwd, settings)
        assert ref[0] == status, (args, ref[0], ref[2][:250])
        result = run(launcher + args, cwd, settings)
        compare(args, result, ref)
        if before is None:
            assert not (cwd / src).exists()
        else:
            assert (cwd / src).read_bytes() == before
        count["accepted" if not status else "rejected"] += 1
        return result

    pair(inputs["compact"], "--check")
    moved = root / "новая папка" / "Nova kit"
    moved.parent.mkdir()
    stage.rename(moved)
    launcher = [moved / "bin/nova"]
    assert not stage.exists()
    for name, src in inputs.items():
        flags = ["--library"] if name == "choose" else []
        for action in ("--check", "--inspect", "--emit-c"):
            pair(src, action, *flags)

    pair(cwd / inputs["compact"], "--backend", "c11", "--emit-c")
    pair(inputs["choose"], "--library", "--inspect", "--partial", "--focus", "choose", "--compact-json")
    pair(inputs["csv"], "--opt-ranges", "--emit-c")
    pair(inputs["entity"], "--no-compact", "--emit-c")
    for mode in ("--ir-count", "--ir-sum", "--ir-reserve view", "--ir-digits",
                 "--ir-fusion lookup", "--ir-fusion project", "--ir-fusion select",
                 "--ir-fusion stream --ir-split"):
        pair(inputs["scores"], "--opt-ir", "--emit-c", *mode.split())
    for name in ("wc", "crlf"):
        src = source(name, (compiler / "alpha" / (name + ".nova")).read_bytes())
        for action in ("--check", "--inspect", "--emit-c"):
            pair(src, "--stream", action)
    wrong = (compiler / "alpha/wc.nova").read_bytes().replace(b"data: &Array", b"data: &mut Array")
    bad = source("rights", wrong)
    pair(bad, "--library", "--check")
    _, _, diag = pair(bad, "--stream", "--check", "--diagnostics=json", status=1)
    assert json.loads(diag)["code"] == "E_STREAM"
    assert not (cwd / "a.out").exists()

    # Each failure must preserve a previously written output and the source.
    out = Path("saved file")
    original = b"previous result\n"
    (cwd / out).write_bytes(original)
    for name, data in (
        ("missing", None), ("empty", b""), ("utf8", b"// \xff\n"),
        ("syntax", b"fn main("), ("type", b"fn main()->i32{return true}"),
        ("borrow", b"fn main()->i32{var a=Array<i32>()\na.push(2)\n"
                   b"let r=&a[0]\na.remove(0)\nreturn r}"),
    ):
        src = source(name, data)
        pair(src, "--diagnostics=json", "--emit-c", "-o", out, status=1)
        assert (cwd / out).read_bytes() == original
    unknown = source("partial", b"fn stable()->usize{return 41}\n"
                     b"fn leaf(n:usize)->usize{return external(n)}\n")
    _, report, _ = pair(unknown, "--library", "--inspect", "--partial", "--focus", "stable",
                        "--diagnostics=json", status=1)
    assert json.loads(report)["status"] == "unknown"
    pair(inputs["compact"], "-o", out, status=1)
    assert (cwd / out).read_bytes() == original
    pair(inputs["entity"], "--inspect", "--store-layout", status=1)

    src = inputs["compact"]
    before = (cwd / src).read_bytes()
    hard = cwd / "hard link"
    os.link(cwd / src, hard)
    sym = cwd / "symbolic link"
    sym.symlink_to(src)
    for target in (src, hard, sym):
        # argparse can display a different program name in its usage line.
        rc, stdout, stderr = run(launcher + [src, "--emit-c", "-o", target], cwd, limited)
        assert rc == 2 and not stdout and b"would overwrite source" in stderr
        assert (cwd / src).read_bytes() == before and (cwd / target).samefile(cwd / src)
        count["protected"] += 1

    # Compare named output too. Different filenames keep one invocation from
    # satisfying the check using a file left by the other.
    for command, path in ((reference, "expected result.c"), (launcher, "actual result.c")):
        compare(path, run(command + [src, "--emit-c", "-o", path], cwd, limited), (0,b"",b""))
    assert (cwd / "expected result.c").read_bytes() == (cwd / "actual result.c").read_bytes()
    assert shutil.which("cc", path=env["PATH"]), "C11 compiler cc required for executable checks"
    for name, extra in (("compact", []), ("csv", ["--opt-ranges"]), ("scores", ["--opt-ir"])):
        program = cwd / ("a.out" if name == "compact" else name + " program")
        assert not program.exists()
        flags = [] if name == "compact" else ["-o", program]
        compare(name, run(launcher + [*extra, inputs[name], *flags], cwd, env), (0,b"",b""))
        compare(name, run([program], cwd, limited), (0,b"",b""))
        count["executed"] += 1
    print(json.dumps(count, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("nova", type=Path, help="installed bin/nova")
    parser.add_argument("compiler", type=Path, help="reference compiler/ directory")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions enabled")
    with TemporaryDirectory() as work:
        check(args.nova.absolute(), args.compiler.absolute(), Path(work))
