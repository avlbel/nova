"""A1 acceptance on Linux. Only run the fixed libraries below with the candidate host."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from model import cases, expected, long_cases

HERE = Path(__file__).resolve().parent
CLI = HERE.parent/"nova01.py"
ENV = dict(os.environ, ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
           UBSAN_OPTIONS="halt_on_error=1")
PROFILES = {
    "start": "() -> State",
    "feed": "(State, &Array<usize>, &mut Array<usize>) -> State",
    "finish": "(State, &mut Array<usize>) -> usize",
}


def run(args, **kw):
    p = sp.run(args, capture_output=True, timeout=60, **kw)
    if p.returncode or p.stderr:
        raise AssertionError((args, p.returncode, p.stderr[:500]))
    return p.stdout


def sources(kits, name):
    file = HERE/(name+".nova")
    common = [sys.executable, "-BS", CLI, "--library", file]
    info = json.loads(run([*common, "--inspect"]))
    assert "main" not in info
    for func, signature in PROFILES.items():
        assert info[func]["signature"] == signature
    plain = run([*common, "--emit-c"])
    result = {"python":plain}
    for path in kits:
        raw = run(["bash", path/"c11.sh", "--diagnostics=json"], input=file.read_bytes())
        assert result.setdefault("b4",raw) == raw
    return result


def build(dest, code, cc, san, defines=()):
    flags = ["-O2"]
    if san:
        flags = ["-O1", "-g", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                 "-fno-omit-frame-pointer", "-fno-pie", "-no-pie"]
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]
    run([cc, "-std=c11", "-pedantic-errors", *flags, *defines, "-x", "c", "-", "-o", dest],
        input=code)
    if san:
        symbols = run(["nm", dest])
        assert b"__asan_report_" in symbols and b"__ubsan_handle_" in symbols


def expect(exe, data=b"", stdout=b"", status=0, stderr=b"", **kw):
    if "stdin" not in kw:
        kw["input"] = data
    sink = kw.pop("sink", sp.PIPE)
    p = sp.run([exe], stdout=sink, stderr=sp.PIPE, env=ENV, timeout=60, **kw)
    if (p.returncode, p.stdout, p.stderr) != (status, stdout, stderr):
        raise AssertionError((exe, len(data), data[:12], status, p.returncode, stderr,
                              p.stderr[:350], (stdout or b"")[:80], (p.stdout or b"")[:80]))


def limits(exe, block):
    tests = [
        (b"", b"!", 0, b""),
        (b"\x01", b"x"*65536 + b"!", 0, b""),
        (b"\x02", b"", -signal.SIGABRT, b"13:13: Nova trap: stack capacity\n"),
        (b"\x03", b"", 1, b"Nova stream: expected byte in 0..255\n"),
        (b"\x04", b"", -signal.SIGABRT, b"23:18: Nova trap: index out of range\n"),
        (b"\x05"*block+b"\x03", b"a", 1, b"Nova stream: expected byte in 0..255\n"),
        (b"\x06", b"", 1, b"Nova stream: expected status in 0..125\n"),
        (b"\x07", b"", 125, b""),
        (b"\x08", b"", 1, b""),
        (b"\x05"*block+b"\x09", b"a", 9, b""),
        (b"\x0a", b"", 1, b"Nova stream: expected byte in 0..255\n"),
    ]
    for row in tests:
        expect(exe,*row)
    # A nonblocking pipe with writer still open causes a short read + ferror.
    # A byte 4 would trap if feed ran on the partial block.
    fd, writer = os.pipe()
    try:
        os.set_blocking(fd, False)
        if block > 1:
            os.write(writer, b"\x04")
        expect(exe, stdin=fd, status=1, stderr=b"Nova stream: read failed\n")
    finally:
        os.close(writer)
        os.close(fd)
    with open("/dev/full","wb") as f:
        for data in (b"", b"\x05"*block+b"\x04"):
            expect(exe, data, None, 1, b"Nova stream: write failed\n", sink=f)
    # Same broken pipe, two inherited dispositions. Python ignores SIGPIPE.
    assert signal.getsignal(signal.SIGPIPE) == signal.SIG_IGN
    reader, writer = os.pipe()
    os.close(reader)
    try:
        expect(exe, stdout=None, status=-signal.SIGPIPE, sink=writer)
        expect(exe, stdout=None, status=1, stderr=b"Nova stream: write failed\n",
               sink=writer, restore_signals=False)
    finally:
        os.close(writer)
    return len(tests)+5


def bounded(wc, cc, san):
    with TemporaryDirectory() as work:
        exe = Path(work)/"short"
        for limit in (5, 6):
            build(exe, wc, cc, san, [f"-DNOVA_CAP={limit}"])
            if limit == 5:
                expect(exe, b"abc def", b"", -signal.SIGABRT, b"43:5: Nova trap: stack capacity\n")
            else:
                expect(exe, b"abc def", b"0 2 7\n")
    return 2


def verify(kits):
    host = (HERE/"host.h").read_bytes()
    for name in ("wc","crlf","fault"):
        for frontend, library in sources(kits,name).items():
            code = library + b"\n" + host
            for cc, san, block in product(("gcc","clang"),(False, True),(4096,17,1)):
                with TemporaryDirectory() as work:
                    exe = Path(work)/"prog"
                    build(exe, code, cc, san, [] if block == 4096 else [f"-DNOVA_STREAM_BLOCK={block}"])
                    if name == "fault":
                        count = limits(exe,block)
                    else:
                        count = 0
                        for _,data in cases():
                            expect(exe, data, expected(name,data))
                            count += 1
                        if block == 4096:
                            for _,data in long_cases():
                                expect(exe, data, expected(name,data))
                                count += 1
                    if name == "wc" and block == 4096:
                        count += bounded(code, cc, san)
                    print(json.dumps(dict(program=name, frontend=frontend, cc=cc, san=san,
                                          block=block, cases=count, unit=sha256(code).hexdigest()),
                                     sort_keys=True), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    args = ArgumentParser()
    args.add_argument("kits", type=Path, nargs="+", help="installed B4 owner directories")
    verify(args.parse_args().kits)
