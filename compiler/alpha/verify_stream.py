"""A4.2. Compare installed programs, fixed-point owner sources and A1 checks."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import chain
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from model import cases, expected, long_cases
from profile_cases import BASE, profile_cases
from verify import HERE, exercise, expect, limits, run
from verify_profile import limited, original_failures


def files(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def refusal(command, env, data=b"", *, code=None):
    p = sp.run(command, env=env, input=data, capture_output=True, timeout=60)
    assert p.returncode > 0 and not p.stdout, (command, p.returncode, p.stderr[:300])
    if code:
        assert p.returncode == 2 and json.loads(p.stderr)["code"] == code, p
    return p.stderr


def install(owner, cc, work, env):
    local = work / "trusted"
    shutil.copytree(owner, local)
    install = ["bash", HERE / "install_stream.sh", "--cc", cc, local]
    first = work / "set one"
    second = work / "set two"
    for dest in (first, second):
        assert not run([*install, dest], env=env, cwd=work)
    assert files(first) == files(second)
    refusal([*install, first], env)
    assert files(first) == files(second)

    # Break only private copies. The original owner is outside the work directory.
    dest = work / "missing"
    for name in ("check", "emit", "prefix.h", "c11.sh", "SHA256SUMS"):
        file = local / name
        saved = file.read_bytes()
        file.write_bytes(saved + b"\n")
        refusal([*install, dest], env)
        assert not dest.exists()
        file.write_bytes(saved)
    (local / "prefix.h").unlink()
    refusal([*install, dest], env)
    assert not dest.exists()
    assert not list(work.glob(".nova-*"))

    moved = work / "комплект α"
    first.rename(moved)
    local.rename(work / "offline")
    link = work / "command"
    link.symlink_to(moved / "bin/nova-stream")
    for folder in (moved, moved / "lib"):
        run(["sha256sum", "--strict", "--quiet", "-c", "SHA256SUMS"], env=env, cwd=folder)
    return link, moved


def modules(cli, owner, work, env):
    for label, src, reason, pos, span in profile_cases():
        if reason:
            err = refusal([cli, "--emit-c", "-"], env, src, code="E_STREAM")
            assert json.loads(err) == dict(code="E_STREAM", reason=reason, pos=pos, span=span)
        else:
            assert not run([cli, "--check", "-"], input=src, env=env)
            out = work / label
            assert not run([cli, "-o", out, "-"], input=src, env=env)
            assert not run([out], input=b"abc", env=env)
    for data in original_failures():
        ref = refusal([owner / "check"], env, data)
        assert refusal([cli, "--emit-c", "-"], env, data) == ref

    # A module accepted by check that really exceeds the default output budget.
    dense = ("\n".join(BASE) + "\nfn f(a:usize)->usize{var x=a\n" +
             ("x=x" + "+a" * 100 + "\n") * 40 + "return x}").encode()
    assert not run([cli, "--check", "-"], input=dense, env=env)
    refusal([cli, "--emit-c", "-"], env, dense, code="B4_EMIT")
    body = run([owner / "emit", "--diagnostics=json", "4194560"], env=env, input=dense)
    n = len(body)
    assert 32 * len(dense) + 256 < n <= 4194560
    refusal([cli, f"--capacity={n-1}", "--emit-c", "-"], env, dense, code="B4_EMIT")
    got = run([cli, f"--capacity={n}", "--emit-c", "-"], env=env, input=dense)
    assert got == (owner / "prefix.h").read_bytes() + body + b"\n" + (HERE.parent / "stream01.h").read_bytes()
    refusal([cli, "--capacity=4194561", "--emit-c", "-"], env, dense, code="B4_INPUT")
    for args in ([], ["--capacity=0", "--check", "-"], ["--check", "--emit-c", "-"],
                 ["--capacity=-1", "--emit-c", "-"], ["-o", ""], ["--emit-c"]):
        refusal([cli, *args], env)
    return [len(dense), n]


def program(nova, cli, kit, name, work, env):
    src = HERE / (name + ".nova")
    data = src.read_bytes()
    code = run([cli, "--emit-c", src], env=env)
    legacy = run(["bash", kit / "c11.sh", "--diagnostics=json"], input=data, env=env)
    assert code == legacy + b"\n" + (HERE.parent / "stream01.h").read_bytes()
    direct = work / ("b4-" + name)
    other = work / ("a3-" + name)
    assert not run([cli, "-o", direct, src], env=env)
    assert not run([nova, "--stream", src, "-o", other])
    count = 0
    for exe in (direct, other):
        if name == "fault":
            count += limits(exe, 4096)
        else:
            for _, data in chain(cases(), long_cases()):
                expect(exe, data, expected(name, data))
                count += 1
    return code, dict(program=name, executions=count, c11=sha256(code).hexdigest())


def check(nova, owner, cc):
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        env = limited(work, cc, ["mv", "chmod", "head", "readlink"])
        (work / "tools/cc").symlink_to(cc)
        cli, kit = install(owner, cc, work, env)
        dense = modules(cli, owner, work, env)
        codes, rows = {}, []
        for name in ("wc", "crlf", "fault"):
            codes[name], result = program(nova, cli, owner, name, work, env)
            rows.append(result)
        assert not list(work.glob(".nova-*"))
        assert (kit / "lib/emit").read_bytes() == (owner / "emit").read_bytes()
        print(json.dumps(dict(cc=cc, dense=dense, pairs=rows), sort_keys=True), flush=True)
        return codes


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("nova", "gcc", "clang"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    a = check(args.nova.absolute(), args.gcc.absolute(), "gcc")
    b = check(args.nova.absolute(), args.clang.absolute(), "clang")
    assert a == b
    observed = [row for name, code in a.items() for row in exercise(name, "b4", code)]
    original = [json.loads(row) for row in (HERE / "checks.jsonl").read_text().splitlines()]
    assert observed == [row for row in original if row["frontend"] == "b4"]
    print(json.dumps(dict(a1_b4=sum(r["cases"] for r in observed))))


if __name__ == "__main__":
    main()
