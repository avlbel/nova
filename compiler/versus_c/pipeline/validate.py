"""Check source locations and both sides of the aborted in-memory transaction."""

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
from versus_c.pipeline.measure import TASKS, COMPILERS, source
from versus_c.pipeline.inputs import expected, pack, edges

INDEX = {"clock": (21, 27, 33), "blend": (20, 26, 32), "stock": (17, 23, 29)}
FNS = {
    "clock": ("slot", "display"),
    "blend": ("pixel", "percent"),
    "stock": ("boxes", "space"),
}

DRIVER = """
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
_Static_assert(sizeof(size_t)*8==WIDTH,"width");
_Static_assert(sizeof(size_t)==sizeof(S_Record),"layout");
int main(int argc,char **argv){
    if(argc!=6 && argc!=9) return 2;
    int fd=open("state",O_RDWR);
    if(fd<0) return 3;
    size_t n=strtoull(argv[2],NULL,10), bytes=(6*n+4)*sizeof(size_t);
    size_t *data=mmap(NULL,bytes,PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    if(data==MAP_FAILED) return 4;
    size_t *out=data+3*n;
    Array_0_usize xs={.data=data,.len=n},ys={.data=data+n,.len=n},zs={.data=data+2*n,.len=n};
    if(argc==9){xs.len=atoi(argv[6]);ys.len=atoi(argv[7]);zs.len=atoi(argv[8]);}
    Array_0_Record rows={.data=(S_Record *)out,.len=atoi(argv[3])};
    Array_0_usize l={.data=out+n,.len=atoi(argv[4])},r={.data=out+2*n,.len=atoi(argv[5])};
    if(*argv[1]=='L') out[0]=fn_FIRST(data[0]);
    else if(*argv[1]=='R') out[0]=fn_SECOND(data[0]);
    else out[3*n]=fn_run(&xs,&ys,&zs,&rows,&l,&r);
    return munmap(data,bytes) || close(fd);
}
"""


def series(task, top):
    for x in (0, 1, 123, top // 255, top - 23, top - 22, top):
        if task == "clock":
            results = [x // 900, x // 3600 * 100 + x // 60 % 60]
        elif task == "blend":
            results = [
                (x * k + 32767) // 65535 if x * k + 32767 <= top else None for k in (255, 100)
            ]
        else:
            results = [(x + 23) // 24 if x + 23 <= top else None, (-x) % 24]
        for j, value in enumerate(results):
            error = f"{6 + 4 * j}:13: Nova trap: overflow" if value is None else ""
            yield "LR"[j], [(x, 0, 0)], (1, 1, 1), ({} if error else {0: value}), error
    for n in (0, 1, 3, 7, 31, 255, 257):
        rows = (edges(task, top) * n)[:n]
        tests = [rows]
        if task == "clock" and n:
            for i in {0, n // 2, n - 1}:
                tests.append(rows[:i] + [(24, top, 60)] + rows[i + 1 :])
        for data in tests:
            for caps in sorted(
                {
                    (n, n, n),
                    (0, 0, 0),
                    (n, 0, 0),
                    (n, n, 0),
                    (n, max(n - 1, 0), n),
                    (n, n, max(n - 1, 0)),
                }
            ):
                writes = {}
                error = ""
                for stage, cap in enumerate(caps):
                    for i, row in enumerate(data):
                        result = expected(task, row)
                        if result is None:
                            writes[3 * n] = i
                            break
                        if i >= cap:
                            error = f"{INDEX[task][stage]}:9: Nova trap: index out of range"
                            break
                        writes[stage * n + i] = result[stage]
                    if error or 3 * n in writes:
                        break
                if not error:
                    writes.setdefault(3 * n, n)
                yield "P", data, caps, writes, error


def exercise(task, exe, runner, bits, cases=series):
    counts = Counter()
    path = exe.parent / "state"
    kind = "I" if bits == 32 else "Q"
    assert array(kind).itemsize * 8 == bits and sys.byteorder == "little"
    for action, rows, caps, writes, stop in cases(task, 2**bits - 1):
        n = len(rows)
        marker = 2**bits - 1 if action == "T" else 0xACED1234
        data = array(kind, pack(rows) + [marker] * (3 * n + 4))
        path.write_bytes(data.tobytes())
        p = sp.run(
            [*split(runner), str(exe), action, str(n), *map(str, caps)],
            cwd=exe.parent,
            timeout=30,
            capture_output=True,
            env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
        )
        assert not p.stdout
        if stop:
            assert p.returncode == -signal.SIGABRT and p.stderr.splitlines()[0] == stop.encode(), (
                task,
                n,
                caps,
                p.stderr,
            )
            assert runner or p.stderr == (stop + "\n").encode()
            counts["abort"] += 1
        else:
            assert p.returncode == 0 and not p.stderr, (task, n, caps, p.stderr)
            counts["success"] += 1
        for offset, value in writes.items():
            data[3 * n + offset] = value
        assert path.read_bytes() == data.tobytes(), (task, action, n, caps, stop)
        counts["writes"] += len(writes)
    return counts


def validate(
    cc,
    bits,
    runner,
    sanitize,
    compilers=COMPILERS,
    program=source,
    cases=series,
    tasks=TASKS,
):
    flags = (
        ["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"] if sanitize else []
    )
    counts = Counter()
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "app"
        for task in tasks:
            a, b = FNS[task]
            tail = DRIVER.replace("FIRST", a).replace("SECOND", b).replace("WIDTH", str(bits))
            for mode, cls in compilers.items():
                c = cls(program(task))
                code = c.build(True)
                if mode == "base":
                    base = c
                else:
                    assert base.info == c.info
                    assert all(c.done[k] == base.done[k] for k in FNS[task])
                sp.run(
                    [
                        *split(cc),
                        "-std=c11",
                        "-O3",
                        *flags,
                        "-x",
                        "c",
                        "-",
                        "-o",
                        str(exe),
                    ],
                    input=(code + tail).encode(),
                    timeout=90,
                    check=True,
                )
                counts.update(exercise(task, exe, runner, bits, cases))
                counts["builds"] += 1
    return dict(counts)


def cli(compilers=COMPILERS, program=source, **options):
    p = argparse.ArgumentParser()
    p.add_argument("--bits", type=int, choices=(32, 64), default=64)
    p.add_argument("--cc", default="cc")
    p.add_argument("--runner", default="")
    p.add_argument("--sanitize", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    print(
        args.bits,
        validate(**vars(args), compilers=compilers, program=program, **options),
        flush=True,
    )


if __name__ == "__main__":
    cli()
