"""Cross-ABI checks of every word at the first failing operation."""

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
from versus_c.records.bench import COMPILERS
from versus_c.records.domain import TASKS, width, record, views, boundaries, pack, source

FN = {
    "raster": ("code", "preview"),
    "fare": ("fee", "total"),
    "page": ("page", "offset"),
    "telemetry": ("band", "rack"),
}
# Load positions in source evaluation order, then the three destinations.
SITES = {
    "raster": (("16:17", "17:17", "18:17"), (20, 26, 32)),
    "fare": (("16:21", "17:21", "18:21"), (19, 25, 31)),
    "page": (("16:21", "17:22", "18:21"), (19, 25, 31)),
    "telemetry": (("17:21", "17:37", "18:23", "18:41"), (19, 25, 31)),
}


def driver(task, bits):
    w = width(task)
    arrays = ",".join(f"a{j}={{.data=data+{j}*n,.len=atoi(argv[{3 + j}])}}" for j in range(w))
    args = ",".join(f"&a{j}" for j in range(w))
    a, b = FN[task]
    return f"""
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
_Static_assert(sizeof(size_t)*8=={bits},"word");
_Static_assert(sizeof(S_Record)=={w - 2}*sizeof(size_t),"layout");
int main(int argc,char **argv){{
    if(argc!={w + 6}) return 2;
    int fd=open("state",O_RDWR);
    if(fd<0) return 3;
    size_t n=strtoull(argv[2],NULL,10), bytes=({w * 2}*n+4)*sizeof(size_t);
    size_t *data=mmap(NULL,bytes,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    if(data==MAP_FAILED) return 4;
    size_t *out=data+{w}*n;
    Array_0_usize {arrays};
    Array_0_Record rows={{.data=(S_Record *)out,.len=atoi(argv[{w + 3}])}};
    Array_0_usize left={{.data=out+{w - 2}*n,.len=atoi(argv[{w + 4}])}};
    Array_0_usize right={{.data=out+{w - 1}*n,.len=atoi(argv[{w + 5}])}};
    if(*argv[1]=='L') out[0]=fn_{a}(data[0]);
    else if(*argv[1]=='R') out[0]=fn_{b}(data[0]);
    else out[{w}*n]=fn_run({args},&rows,&left,&right);
    return munmap(data,bytes) || close(fd);
}}
"""


def scalar(task, changed, side, v, top):
    if task == "raster":
        levels = 63 if changed else 31
        if v * levels + 127 > top:
            return None, ("6:13", "10:14")[side]
        # Check the intermediate before the final division as well.
        code = views(task, (v,), changed)[0]
        if side and code * 255 + levels // 2 > top:
            return None, "10:13"
    if task == "fare":
        if v * (9 if changed else 7) + 50 > top:
            return None, ("6:13", "10:17")[side]
    return views(task, (v, v), changed)[side], ""


def oracle(task, changed, rows, caps, marker, top):
    n = len(rows)
    w = width(task)
    slots = w - 2
    inputs, outputs = caps[:w], caps[w:]
    loads, stores = SITES[task]
    buf = [marker] * (w * n + 4)
    for i in range(inputs[0]):
        for j in range(1, w):
            if i >= inputs[j]:
                return buf, loads[j] + ": Nova trap: index out of range"
        if i >= outputs[0]:
            return buf, f"{stores[0]}:9: Nova trap: index out of range"
        buf[i * slots : i * slots + slots] = record(task, rows[i])
    for side in range(2):
        for i in range(outputs[0]):
            v = buf[i * slots + (side if slots == 2 else 0)]
            dst, site = scalar(task, changed, side, v, top)
            if site:
                return buf, site + ": Nova trap: overflow"
            if i >= outputs[side + 1]:
                return buf, f"{stores[side + 1]}:9: Nova trap: index out of range"
            buf[(slots + side) * n + i] = dst
    buf[w * n] = outputs[0]
    return buf, ""


def cases(task, changed, top):
    w = width(task)
    for side in (0, 1):
        m, c = ((63 if changed else 31), 127) if task == "raster" else ((9 if changed else 7), 50)
        edge = (top - c) // m
        for v in (0, 1, 255, edge, edge + 1, top):
            value, site = scalar(task, changed, side, v, top)
            want = [top] * (w + 4)
            if value is not None:
                want[0] = value
            yield (
                "LR"[side],
                [(v,) * w],
                [1] * (w + 3),
                top,
                want,
                site + ": Nova trap: overflow" if site else "",
            )
    for n in (0, 1, 2, 17, 256, 257):
        rows = (boundaries(task, top) * n)[:n]
        full = (n,) * (w + 3)
        lengths = {full, (0,) * len(full)}
        for j in {0, n // 2, max(n - 1, 0)}:
            for index in range(len(full)):
                lengths.add(full[:index] + (j,) + full[index + 1 :])
            lengths.add((n,) + (j,) * (w + 2))
            lengths.add((j,) + (n,) * (w - 1) + (n, j, 0))
            lengths.add((n,) * w + (n, j, j))
        for caps in sorted(lengths):
            for marker in (top, 137) if caps[0] < caps[w] else (top,):
                want, stop = oracle(task, changed, rows, caps, marker, top)
                yield "P", rows, caps, marker, want, stop


def exercise(task, changed, exe, bits, runner, inputs=cases):
    result = Counter()
    kind = "I" if bits == 32 else "Q"
    assert array(kind).itemsize * 8 == bits and sys.byteorder == "little"
    file = exe.parent / "state"
    for action, rows, caps, marker, want, stop in inputs(task, changed, 2**bits - 1):
        src = pack(rows)
        initial = [marker] * len(want) if isinstance(marker, int) else marker
        assert len(initial) == len(want)
        file.write_bytes(array(kind, src + initial).tobytes())
        p = sp.run(
            [*split(runner), str(exe), action, str(len(rows)), *map(str, caps)],
            cwd=exe.parent,
            capture_output=True,
            timeout=30,
            env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
        )
        assert not p.stdout
        if stop:
            assert p.returncode == -signal.SIGABRT and p.stderr.splitlines()[:1] == [
                stop.encode()
            ], (task, caps, action, stop, p.stderr)
            assert runner or p.stderr == (stop + "\n").encode()
            result["abort"] += 1
        else:
            assert p.returncode == 0 and not p.stderr, (task, action, caps, p.stderr)
            result["success"] += 1
        assert file.read_bytes() == array(kind, src + want).tobytes(), (task, action, caps, stop)
    return result


def cli(modes=COMPILERS, tasks=TASKS, inputs=cases):
    parser = argparse.ArgumentParser()
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--bits", type=int, choices=(32, 64), default=64)
    parser.add_argument("--runner", default="")
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--changed", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    flags = (
        ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
        if args.sanitize
        else []
    )
    count = Counter()
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "app"
        for task in tasks:
            for key, cls in modes.items():
                compiler = cls(source(task, args.changed))
                code = compiler.build(True)
                if key == "base":
                    base = compiler
                else:
                    assert compiler.info == base.info
                    assert all(compiler.done[k] == base.done[k] for k in FN[task])
                sp.run(
                    [*split(args.cc), "-std=c11", "-O3", *flags, "-x", "c", "-", "-o", str(exe)],
                    input=(code + driver(task, args.bits)).encode(),
                    check=True,
                    timeout=90,
                )
                count.update(exercise(task, args.changed, exe, args.bits, args.runner, inputs))
                count["builds"] += 1
    print(args.bits, dict(count), flush=True)


if __name__ == "__main__":
    cli()
