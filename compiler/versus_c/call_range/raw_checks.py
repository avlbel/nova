"""Direct execution with shared input and output, including simultaneous arithmetic and index errors."""

import argparse
from array import array
from collections import Counter
import os
from pathlib import Path
from shlex import split
import signal
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.call_range.raw import SITES, HAND, expected, first, last, variants

DRIVER = r"""
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
int main(int argc,char **argv) {
    if(argc!=3 || sizeof(size_t)*8!=WIDTH) return 2;
    size_t n=strtoull(argv[1],NULL,10), cap=strtoull(argv[2],NULL,10);
    if(n>4096 || cap>n+3) return 3;
    int fd=open("arrays",O_RDWR);
    if(fd<0) return 4;
    size_t bytes=(n+4)*sizeof(size_t)*2;
    size_t *data=(size_t *)mmap(NULL,bytes,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    if(data==MAP_FAILED) return 5;
    dispatch(n,data,cap,data+n+4);
    return munmap(data,bytes) || close(fd);
}
"""


def checked_result(m, x, top):
    # The mathematical rounded result can still fit even after the initial
    # addition exceeds the word. Model intermediate stops independently.
    if m == "C" and x + 23 > top:
        return None
    value = expected(m, x)
    return value if value <= top else None


def probes(m, bits, adaptive=False):
    top = 2**bits - 1
    end = last(m, top)
    mask = 2 ** HAND[m][-1] - 1
    assert mask < end
    if adaptive:
        for i in (512, 513, 2303, 2304, 2559, 2560, 2561, 2816, 3072, 4095):
            xs = [mask] * (i + 1)
            xs[0] = xs[256] = end
            yield xs.copy(), i + 1
            xs[i] = end + 1
            yield xs.copy(), i + 1
            yield xs.copy(), i
    for n in (0, 1, 2, 255, 256, 257, 511, 512, 513, 1025):
        edge = [0, mask, 1, mask - 1, mask + 1, end - 1, end]
        xs = [edge[i % len(edge)] for i in range(n)]
        yield xs, n
        yield [mask] * n, n + 3
        if n:
            yield xs, n - 1
    for i in (0, 1, 255, 256, 257, 511, 512):
        xs = [mask] * i + [end + 1, top, 0]
        yield xs, len(xs)
        yield xs, i
        if i:
            yield xs, i - 1
        yield [end] * i + [top, 0], i + 2


def check(exe, m, runner, bits, adaptive=False):
    path = exe.parent / "arrays"
    counts = Counter()
    pack = "I" if bits == 32 else "Q"
    assert array(pack).itemsize * 8 == bits and sys.byteorder == "little"
    top = 2**bits - 1
    for xs, cap in probes(m, bits, adaptive):
        n = len(xs)
        result = array(pack, xs + [0xA5A5A5A5] * 4 + [0x5A5A5A5A] * (n + 4))
        path.write_bytes(result.tobytes())
        error = None
        for i, x in enumerate(xs):
            value = checked_result(m, x, top)
            if value is None:
                error = SITES[m] + ": Nova trap: overflow"
                break
            if i >= cap:
                error = "7:9: Nova trap: index out of range"
                break
            result[n + 4 + i] = value
            counts["writes"] += 1
        p = sp.run(
            [*split(runner), str(exe), str(n), str(cap)],
            cwd=exe.parent,
            capture_output=True,
            timeout=30,
            env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
        )
        assert not p.stdout
        if error is None:
            assert p.returncode == 0 and not p.stderr, (m, n, cap, p.returncode, p.stderr)
            counts["success"] += 1
        else:
            assert p.returncode == -signal.SIGABRT, (m, n, cap, p.returncode, p.stderr)
            assert p.stderr.splitlines()[0] == error.encode(), (m, n, cap, error, p.stderr)
            if not runner:
                assert p.stderr == (error + "\n").encode()
            counts["stops"] += 1
        assert path.read_bytes() == result.tobytes(), (m, n, cap, error)
    return counts


def validate(cc, bits, runner, sanitize, adaptive=False):
    flags = (
        ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"] if sanitize else []
    )
    totals = Counter()
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "test"
        for m, expr in first().items():
            choices = variants(m, expr)
            if adaptive:
                from versus_c.call_range.adapt import Adaptive

                choices = {"adapt": Adaptive(expr)}
            for mode, kernel in choices.items():
                lang, std = ("c++", "c++20") if mode == "cpp" else ("c", "c11")
                src = kernel.generate() + DRIVER.replace("WIDTH", str(bits))
                sp.run(
                    [*split(cc), "-std=" + std, "-O3", *flags, "-x", lang, "-", "-o", str(exe)],
                    input=src.encode(),
                    cwd=work,
                    check=True,
                    timeout=90,
                )
                totals.update(check(exe, m, runner, bits, adaptive))
                totals["builds"] += 1
    return dict(totals)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--bits", type=int, choices=(32, 64), default=64)
    p.add_argument("--cc", default="cc")
    p.add_argument("--runner", default="")
    p.add_argument("--sanitize", action="store_true")
    p.add_argument("--adaptive", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    print(args.bits, validate(**vars(args)))
