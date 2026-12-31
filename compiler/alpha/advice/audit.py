"""Cross-check A9 byte offsets, the original A4 refusal, and the proposed modules."""
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from samples import HERE, LAB, INSERT, a8, changed, check, expected, fixtures
from verify import build, run
from verify_profile import limited
from judge import data, trial


def verify_a3(nova, path, source, sites):
    for i, offset in enumerate(sites):
        # Apply the edits one by one in program order. Use the independent
        # Python type checker to identify the move before each next use.
        path.write_bytes(source)
        p = sp.run([nova, "--stream", "--check", "--diagnostics=json", path],
                   capture_output=True, timeout=30)
        err = json.loads(p.stderr)
        assert not p.stdout and p.returncode == 1 and err["code"] == "E_MOVE", err
        start = offset + len(INSERT) * i
        before = source[:start].decode().replace(chr(13) + chr(10), chr(10)).replace(chr(13), chr(10))
        pos = f"{1 + before.count(chr(10))}:{1 + len(before.split(chr(10))[-1])}"
        [move] = err["related"]
        assert move["role"] == "move" and move["pos"] == pos, (err, pos)
        assert source[start:].startswith(move["name"].encode())
        source = changed(source, [start])
    path.write_bytes(source)
    assert not run([nova, "--stream", "--check", path])
    return source


def references(work, nova, stream, rows):
    controls = []
    accepted = advice = sites = 0
    for name, src, offsets, category in rows:
        err = check(stream.parent.parent / "lib/check", src)
        wire = expected(err, offsets)
        accepted += int(not err)
        controls.append((category, name, src, err, wire))
        if offsets:
            fixed = verify_a3(nova, work / "input.nova", src, offsets)
            assert fixed == changed(src, offsets)
            assert not run([stream, "--check", "-"], input=fixed)
            controls.append(("repaired", name, fixed, b"", b""))
            advice += 1
            sites += len(offsets)
        if category in ("transfer", "receiver") and name in {
                "last-use", "prior-use-only", "fixed-then-last-use", "other-push", "other-input"}:
            # Legal last transfers in A3. A4 excludes them from its subset.
            path = work / "transfer.nova"
            path.write_bytes(src)
            assert not run([nova, "--stream", "--check", path])
            assert json.loads(err)["reason"] == "body" and not offsets
    print(json.dumps(dict(modules=len(rows), unique=len({r[1] for r in rows}),
                          groups=Counter(r[-1] for r in rows), accepted=accepted,
                          advice=advice, edits=sites, unchanged=len(rows)-advice),
                     sort_keys=True), flush=True)
    return controls


def verify_build(work, kit, cc, controls):
    work.mkdir()
    env = limited(work, cc, ["mv"])
    pair = work / "check pair"
    assert not run(["bash", HERE / "build.sh", "--cc", cc, kit, pair], cwd=work, env=env)
    moved = work / "каталог"
    pair.rename(moved)
    run(["bash", "-ec", 'source ./owner_sources.sh; owner_sources "$1"', "sources", work],
        env=env, cwd=LAB.parent / "bootstrap")
    src = b"".join(p.read_bytes() for p in (work / "check.nova", LAB / "stream_check.nova",
                                            HERE / "advice.nova"))
    assert not run([kit / "check"], input=src, env=env)
    code = run(["bash", kit / "c11.sh", "--diagnostics=json"], input=src, env=env)
    (work / "lexer.c").write_bytes(code)
    for name in ("probe_arrays.h", "emit_diagnostics.h", "bridge.c"):
        shutil.copyfile(LAB.parent / "bootstrap" / name, work / name)
    san = work / "san"
    build(san, (HERE / "driver.c").read_bytes(), cc, True, ["-I", str(work)])
    for i, prog in enumerate((moved / "check", moved / "suggest", san)):
        for group, name, sample, old, new in controls:
            actual = check(prog, sample)
            assert actual == (new if i else old), (cc, prog, group, name, actual, old, new)
        p = sp.run([prog, "-"], input=b"", capture_output=True, env=env, timeout=10)
        assert p.returncode == 2 and not p.stdout
        assert json.loads(p.stderr) == dict(code="B4_INPUT", reason="arguments", pos=None, span=None)
    print(json.dumps(dict(cc=cc, nova=len(src), generated=len(code), cases=len(controls),
                          check=(moved / "check").stat().st_size,
                          suggest=(moved / "suggest").stat().st_size), sort_keys=True), flush=True)


def exercise(work, nova, stream):
    examples = list(data("W", True))
    assert len(examples) == 358
    for name, src, sites, category in a8():
        if category != "A8":
            continue
        fixed = changed(src, sites)
        source = work / "fix.nova"
        source.write_bytes(fixed)
        for tag, tool in (("A3", [nova, "--stream"]), ("A4", [stream])):
            exe = work / f"{name}-{tag}"
            assert not run([*tool, "-o", exe, source])
            assert trial(exe, examples, all_inputs=True) == len(examples)
            print(json.dumps(dict(name=name, tool=tag, passed=len(examples)), sort_keys=True))


def main(nova, stream, gcc, clang):
    rows = list(fixtures())
    assert len(rows) == 291 and len({(r[0], r[-1]) for r in rows}) == len(rows)
    with TemporaryDirectory() as temp:
        work = Path(temp)
        controls = references(work, nova, stream, rows)
        for cc, kit in (("gcc", gcc), ("clang", clang)):
            verify_build(work / cc, kit, cc, controls)
        exercise(work, nova, stream)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        raise SystemExit("python3 -BS audit.py NOVA NOVA_STREAM OWNER_GCC OWNER_CLANG")
    main(*(Path(x).absolute() for x in sys.argv[1:]))
