"""A10. Compare distribution contents and installed responses, including an old A4."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from samples import LAB, a8, changed, check, expected, fixtures
from masks import module
from verify import run
from verify_profile import limited
from verify_stream import files, refusal
from judge import data, trial

EXTRA = {"bin/nova-suggest", "lib/suggest", "lib/SUGGEST.sha256",
         "examples/reborrow-error.nova", "SUGGEST.md"}


def modes(root):
    return {str(p.relative_to(root)): p.stat().st_mode & 0o111 for p in root.rglob("*")
            if p.is_file()}


def install(work, owner, previous, cc, env):
    local = work / "trusted"
    shutil.copytree(owner, local)
    base = work / "base"
    command = ["bash", LAB / "install_stream.sh", "--cc", cc]
    option = [*command, "--with-advice", local]
    assert not run([*command, local, base], cwd=work, env=env)
    plain = files(base)
    assert plain == files(previous) and modes(base) == modes(previous)
    new = work / "new"
    for dest in (new, work / "again"):
        assert not run([*option, dest], cwd=work, env=env)
    full = files(new)
    assert full == files(work / "again") and modes(new) == modes(work / "again")
    assert set(full) == set(plain) | EXTRA
    for name in plain:
        assert modes(new)[name] == modes(base)[name]
        if name == "SHA256SUMS":
            assert full[name].startswith(plain[name])
        else:
            assert full[name] == plain[name]
    extra = sum(map(len, full.values())) - sum(map(len, plain.values()))
    assert 0 < extra <= 160 * 1024
    for folder in (new, new / "lib"):
        run(["sha256sum", "--strict", "--quiet", "-c", "SHA256SUMS"], env=env, cwd=folder)
    run(["sha256sum", "--strict", "--quiet", "-c", "SUGGEST.sha256"], env=env, cwd=new / "lib")
    refusal([*option, new], env)
    assert full == files(new)
    old_file = work / "existing"
    old_file.write_bytes(b"keep")
    refusal([*option, old_file], env)
    assert old_file.read_bytes() == b"keep"
    link = work / "old-link"
    link.symlink_to("missing")
    refusal([*option, link], env)
    assert link.is_symlink() and os.readlink(link) == "missing"
    damaged = work / "damaged"
    for name in ("SHA256SUMS", "check", "emit", "prefix.h", "c11.sh"):
        f = local / name
        raw = f.read_bytes()
        f.write_bytes(raw + b"\n")
        refusal([*option, damaged], env)
        assert not damaged.exists()
        f.write_bytes(raw)
    assert not list(work.glob(".nova-*"))
    local.rename(work / "offline")
    moved = work / "комплект α"
    new.rename(moved)
    return moved, dict(ordinary=len(plain), files=len(full), extra=extra,
                       sha256=sha256(plain["SHA256SUMS"]).hexdigest(),
                       augmented=sha256(full["SHA256SUMS"]).hexdigest())


def independent(work):
    folder = work / "minimal"
    folder.mkdir()
    for name in ("bash", "readlink", "sha256sum", "cmp"):
        (folder / name).symlink_to(shutil.which(name))
    return dict(PATH=str(folder), TMPDIR=str(work / "does not exist"), LC_ALL="C")


def initial_tests(work, moved, link, env, tiny):
    src = moved / "examples/reborrow-error.nova"
    text = src.read_bytes()
    original = files(moved)
    answer = expected(check(moved / "lib/check", text), (296,))
    assert refusal([link, src], tiny, code="B4_PROFILE") == answer
    p = sp.run([link, "./examples/reborrow-error.nova"], cwd=moved,
               capture_output=True, timeout=10, env=tiny)
    assert (p.returncode, p.stdout, p.stderr) == (2, b"", answer)
    for args in ([], ["-o", "file"], ["--check"], [""], ["a", "b"]):
        assert b"usage:" in refusal([link, *args], tiny)
    assert b'"suggest":' not in refusal([link, work / "absent"], tiny)
    fifo = work / "one stream"
    os.mkfifo(fifo)
    with sp.Popen([link, fifo], env=tiny, stdout=sp.PIPE, stderr=sp.PIPE) as proc:
        try:
            run(["bash", "-c", 'cat > "$1"', "write", fifo], input=text, env=env)
            out, err = proc.communicate(timeout=10)
            assert (proc.returncode, out, err) == (2, b"", answer)
        finally:
            if proc.poll() is None:
                proc.kill()
    assert files(moved) == original
    cmd = moved / "bin/nova-stream"
    for name in ("suggest", "SUGGEST.sha256", "check", "emit", "prefix.h", "stream01.h", "SHA256SUMS"):
        file = moved / "lib" / name
        contents = file.read_bytes()
        file.write_bytes(contents + b"\n")
        err = refusal([link, src], tiny)
        assert err and b'"suggest":' not in err
        if name in ("suggest", "SUGGEST.sha256"):
            assert not run([cmd, "--check", "-"], env=env, input=changed(text, (296,)))
        file.write_bytes(contents)
    for name in EXTRA:
        file = moved / name
        saved = work / "offline-file"
        file.rename(saved)
        assert not run([cmd, "--check", "-"], env=env, input=changed(text, (296,)))
        if name.startswith("lib/"):
            assert b'"suggest":' not in refusal([link, src], tiny)
        saved.rename(file)
    assert files(moved) == original
    assert refusal([link, src], tiny, code="B4_PROFILE") == answer
    fixed = work / "fixed"
    assert not run([cmd, "-o", fixed, "-"], input=changed(text, (296,)), env=env)
    assert run([fixed], env=tiny, input=b"") == b"A\n"


def responses(work, moved, link, env, tiny):
    base = work / "base/lib/check"
    cli = moved / "bin/nova-stream"
    rows = list(fixtures())
    for mask in range(256):
        src, offsets = module(mask)
        rows.append((f"mask-{mask}", src, offsets, "masks"))
    hints = 0
    file = work / "filename α"
    for name, src, sites, group in rows:
        err = check(base, src)
        wire = expected(err, sites)
        assert check(work / "again/lib/suggest", src) == wire, (group, name)
        file.write_bytes(src)
        for args, reply, path, input_bytes in (
                ([cli, "--check", "-"], err, env, src), ([link, "-"], wire, tiny, src),
                ([link, file], wire, tiny, b"")):
            p = sp.run(args, input=input_bytes, env=path, capture_output=True, timeout=20)
            assert (p.returncode, p.stdout, p.stderr) == (2 if reply else 0, b"", reply), (
                args, group, name, p.returncode, p.stderr[:200])
        assert file.read_bytes() == src
        if sites:
            hints += 1
            doc = json.loads(p.stderr)["suggest"]
            assert not run([cli, "--check", "-"], input=changed(src, doc["at"]), env=env)
    assert len(rows) == 547 and hints == 305
    return dict(cases=len(rows), response_checks=len(rows)*3,
                direct_checks=len(rows)*2, verified_hints=hints)


def exercise(work, moved, env):
    samples = list(data("W", True))
    total = 0
    for label, src, sites, group in a8():
        if group != "A8":
            continue
        exe = work / label
        cli = moved / "bin/nova-stream"
        refusal([cli, "-o", exe, "-"], env, src, code="B4_PROFILE")
        assert not exe.exists()
        assert not run([cli, "-o", exe, "-"], env=env, input=changed(src, sites))
        n = trial(exe, samples, all_inputs=True)
        assert n == 358
        total += n
    assert total == 716
    return total


def audit(owner, old, cc):
    with TemporaryDirectory() as temp:
        work = Path(temp)
        env = limited(work, cc, ["mv", "chmod", "head", "readlink"])
        (work / "tools/cc").symlink_to(cc)
        moved, stats = install(work, owner, old, cc, env)
        tiny = independent(work)
        link = work / "via link"
        link.symlink_to(moved / "bin/nova-suggest")
        initial_tests(work, moved, link, env, tiny)
        stats.update(responses(work, moved, link, env, tiny))
        stats.update(cc=cc, streams=exercise(work, moved, env))
        assert not list(work.glob(".nova-*"))
        print(json.dumps(stats, sort_keys=True), flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        raise SystemExit("python3 -BS installed.py GCC_OWNER CLANG_OWNER GCC_OLD CLANG_OLD")
    for pos, cc in enumerate(("gcc", "clang"), 1):
        audit(Path(sys.argv[pos]).absolute(), Path(sys.argv[pos + 2]).absolute(), cc)
