"""Cross-check A4 declarations using A3 and two trusted ordinary owner kits."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from profile_cases import BASE, profile_cases
from verify import ENV, HERE, build, run


def limited(work, cc, extra=()):
    tools = work / "tools"
    tools.mkdir()
    required = ("bash as ld grep sed awk cmp cat dirname basename cp ln mkdir mktemp "
                "rm realpath sha256sum").split()
    for name in [cc, *required, *extra]:
        (tools / name).symlink_to(Path(shutil.which(name)).absolute())
    for name in ("python", "python3", "git"):
        assert not shutil.which(name, path=str(tools))
    return dict(ENV, PATH=str(tools), TMPDIR=str(work))


def accepted(nova, casefile, samples):
    count = Counter()
    seen = set()
    for label, src, reason, pos, _ in samples:
        assert src not in seen, label
        seen.add(src)
        casefile.write_bytes(src)
        assert not run([nova, "--library", "--check", casefile])
        p = sp.run([nova, "--stream", "--check", "--diagnostics=json", casefile],
                   capture_output=True, timeout=30)
        if reason:
            assert p.returncode == 1 and not p.stdout, (label, p)
            err = json.loads(p.stderr)
            assert err["code"] == "E_STREAM" and err["pos"] == pos, (label, err)
            assert reason in err["message"], (label, err)
        else:
            assert (p.returncode, p.stdout, p.stderr) == (0, b"", b""), label
        count[reason or "accepted"] += 1
    return count


def original_failures():
    src = ("\n".join(BASE) + "\n").encode()
    return [
        b"", b"\xff", b" " * 131073, src.ljust(131073),
        src + b"\xff", src + b"\nfn bad(",
        src.replace(b"fn feed", b"fn other").replace(b"return s }", b"return missing() }"),
        src.replace(b" -> usize", b" -> int[0..125]"),
        src.replace(b"count: usize", b"count: int[0..10]"),
        b"struct X { k: usize }\n" + src.replace(b"count: usize", b"count: X")
                                      .replace(b"count: 0", b"count: X { k: 0 }"),
        src.replace(b"struct State", b"entity State"),
    ]


def compare(checks, label, data, expected, env):
    for check in checks:
        p = sp.run([check], input=data, capture_output=True, timeout=30, env=env)
        assert (p.returncode, p.stdout, p.stderr) == expected, (check, label, p, expected)


def owner(cc, kit, work, samples):
    work.mkdir()
    env = limited(work, cc)
    profile = work / "check stream"
    run(["bash", HERE / "build_profile.sh", "--cc", cc, kit, profile], env=env, cwd=work)

    # Rebuild the checker with ASan and UBSan from exactly the same Nova source.
    run(["bash", "-ec", 'source ./owner_sources.sh; owner_sources "$1"', "sources", work],
        env=env, cwd=HERE.parent / "bootstrap")
    old = (work / "check.nova").read_bytes()
    source = old + (HERE / "stream_check.nova").read_bytes()
    assert len(source) <= 131072
    code = run(["bash", kit / "c11.sh", "--diagnostics=json"], input=source, env=env)
    (work / "lexer.c").write_bytes(code)
    for name in ("probe_arrays.h", "emit_diagnostics.h", "bridge.c"):
        shutil.copyfile(HERE.parent / "bootstrap" / name, work / name)
    san = work / "san"
    build(san, (HERE.parent / "bootstrap/native_check_driver.c").read_bytes(), cc, True,
          ["-DB4_STREAM", "-I", str(work)])

    binaries = set()
    checks = [profile, san]
    for label, src, reason, pos, span in samples:
        assert not run([kit / "check"], input=src, env=env)
        body = run([kit / "emit", "--diagnostics=json"], input=src, env=env)
        assert body
        result = (0, b"", b"")
        if reason:
            diagnostic = dict(code="E_STREAM", reason=reason, pos=pos, span=span)
            error = json.dumps(diagnostic, separators=(",", ":")).encode() + b"\n"
            result = (2, b"", error)
        compare(checks, label, src, result, env)
        if label.startswith("rights-"):
            # Deliberately skip the new check on these fixed, inert functions.
            # Do not execute the resulting programs.
            program = work / label
            build(program, (kit / "prefix.h").read_bytes() + body +
                  b"\n" + (HERE.parent / "stream01.h").read_bytes(), cc, False)
            binaries.add(program.read_bytes())
    assert len(binaries) == 1
    for src in original_failures():
        ref = sp.run([kit / "check"], input=src, capture_output=True, timeout=30, env=env)
        assert ref.returncode == 2 and not ref.stdout and ref.stderr
        compare(checks, "original refusal", src, (2, b"", ref.stderr), env)
    src = ("\n".join(BASE) + "\n").encode()
    for n in (131071, 131072):
        compare(checks, n, src.ljust(n), (0, b"", b""), env)
    for name in ("wc", "crlf", "fault"):
        compare(checks, name, (HERE / (name + ".nova")).read_bytes(), (0, b"", b""), env)
    return dict(cc=cc, original=len(old), nova=len(source), c11=len(code),
                preserved=len(original_failures()), accepted_controls=5, rights_elf=len(binaries))


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("nova", "gcc", "clang"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    samples = list(profile_cases())
    assert len(samples) == 104 and sum(s[0].startswith("rights-") for s in samples) == 8
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        counts = accepted(args.nova.absolute(), work / "input.nova", samples)
        print(json.dumps(counts, sort_keys=True), flush=True)
        for cc in ("gcc", "clang"):
            row = owner(cc, getattr(args, cc).absolute(), work / ("owner " + cc), samples)
            print(json.dumps(row, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
