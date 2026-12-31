"""One FIFO producer, source/output aliases and interrupted publication on Linux."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
import signal
import subprocess as sp
from tempfile import TemporaryDirectory


def contents(work):
    return {p.relative_to(work): (p.lstat().st_ino, p.lstat().st_mode,
                                 p.readlink() if p.is_symlink() else
                                 p.read_bytes() if p.is_file() else None)
            for p in work.rglob("*")}


def test(nova, alpha, root):
    work = root / "проект α"
    work.mkdir()
    env = dict(os.environ, TMPDIR=str(work), HOME=str(work))
    count = Counter()
    src = work / "вход 1.nova"
    data = (alpha / "wc.nova").read_bytes()
    src.write_bytes(data)
    fifo = work / "one writer"
    os.mkfifo(fifo)
    result = work / "new result"

    def invoke(*args, stdin=b"", fail=False, out=sp.PIPE, settings=env):
        before = contents(work)
        with sp.Popen([nova, *args], cwd=work, env=settings, start_new_session=True,
                      stdin=sp.PIPE, stdout=out, stderr=sp.PIPE) as p:
            try:
                stdout, stderr = p.communicate(stdin, timeout=5)
            except sp.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.communicate()
                raise
            if fail:
                assert p.returncode > 0 and not stdout, (args, p.returncode, stderr[:300])
            else:
                assert p.returncode == 0 and not stderr, (args, p.returncode, stderr[:300])
        after = contents(work)
        if not fail and "-o" in args:
            after.pop(result.relative_to(work))
        assert before == after, (args, before.keys() ^ after.keys())
        count["refused" if fail else "accepted"] += 1
        return stdout

    def once(*args):
        # The writer closes the FIFO before the compiler can finish reading it.
        with sp.Popen(["sh", "-ec", 'exec cat "$1" > "$2"', "writer", src, fifo]) as writer:
            try:
                value = invoke(*args, fifo.name)
                assert writer.wait(timeout=2) == 0
                return value
            finally:
                if writer.poll() is None:
                    writer.kill()

    code = invoke("--emit-c", src.name)
    assert code and invoke("--emit-c", "-", stdin=data) == code
    assert once("--emit-c") == code
    assert not once("-o", result.name)
    p = sp.run([result], cwd=work, env=env, input=b"a b\r\nc", capture_output=True, timeout=5)
    assert (p.returncode, p.stdout, p.stderr) == (0, b"1 3 6\n", b"")
    assert not invoke("--check", "-", stdin=data.rjust(131072))
    for bad in (b"", data[:-2], data.ljust(131073), data + b"\xff", data.ljust(262144)):
        invoke("--emit-c", "-", stdin=bad, fail=True)
    for mode in (("--emit-c",), ("-o", "failed")):
        invoke("--capacity=1", *mode, src.name, fail=True)

    for path in (src, result):
        hard, soft = (work / (path.name + suffix) for suffix in (".hard", ".soft"))
        os.link(path, hard)
        soft.symlink_to(path.name)
        for target in (path, hard, soft):
            invoke("-o", target.name, src.name, fail=True)
    (work / "dangling").symlink_to("never created")
    invoke("-o", "dangling", src.name, fail=True)
    with open("/dev/full", "wb", buffering=0) as out:
        invoke("--emit-c", src.name, fail=True, out=out)

    # The driver starts writing the requested binary and only then fails.
    marker = root / "compiler started"
    driver = work / "cc"
    driver.write_text('#!/bin/sh\nwhile [ "$#" -ge 2 ]; do\n'
                      '  if [ "$1" = -o ]; then\n'
                      '    echo partial > "$2" && echo reached > "$MARKER"\n'
                      '    exit 17\n  fi\n  shift\ndone\nexit 19\n')
    driver.chmod(0o700)
    for name in ("gcc", "clang"):
        (work / name).symlink_to(driver.name)
    fake = dict(env, PATH=str(work) + os.pathsep + env["PATH"], MARKER=str(marker))
    invoke("-o", "partial", src.name, fail=True, settings=fake)
    assert marker.read_bytes() == b"reached\n"
    print(json.dumps(count, sort_keys=True))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("nova", type=Path)
    parser.add_argument("alpha", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions enabled")
    with TemporaryDirectory() as tmp:
        test(args.nova.absolute(), args.alpha.absolute(), Path(tmp))
