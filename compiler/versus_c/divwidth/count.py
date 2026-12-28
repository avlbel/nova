"""Count executed unsigned divisions in a copy of the native code, no timings."""
import argparse
import json
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

from build import HERE, FLAGS, MODES, REFS, targets, build
from inputs import GRID, ZERO, expected

HOST = r"""
#include <stdio.h>
#include <stdint.h>
extern size_t fn_run(size_t, size_t, size_t);
uint64_t div_count;
int main(void) {
    size_t n,r,w;
    while (scanf("%zu%zu%zu", &n, &r, &w)==3) {
        div_count=0;
        size_t out=fn_run(n,r,w);
        printf("%zu %zu\n",out,(size_t)div_count);
    }
    return !feof(stdin);
}
"""
DIV = re.compile(r"^(\s*div[lq]?\s+)", re.M)


def predicted(cc, task, mode, n, r, w):
    if mode in ("ready", "guarded", "lazy"):
        if not w:
            return 0
        if mode=="ready" or (mode=="guarded" and cc=="gcc"):
            return 1
        return int(n>0)
    if cc=="gcc":
        return n if task=="legacy" else 2*n
    shifts = {"world":(0,15), "legacy":(3,)}.get(task,(3,16))
    total = 0
    for _ in range(n):
        r = (r*48271+1)%2147483647
        total += sum((r>>s)>=w for s in shifts)
    return total


def count(d, cc, task, mode, archives):
    report = build(d, cc, task, mode)
    for archive in archives:
        assert archive[cc,task,mode]["binary"] == report["binary"]
    def run(*cmd):
        sp.run(cmd, check=True, cwd=d)

    run(cc, "-std=c11", *FLAGS, "-I", d, "-I", HERE.parent, "-S", "lib.c", "-o", "lib.s")
    run(cc, *FLAGS, "-c", "lib.s", "-o", "again.o")
    for obj in ("lib.o","again.o"):
        run("objcopy", "-O", "binary", "--only-section=.text", obj, obj+".bin")
    a,b = [(d/name).read_bytes() for name in ("lib.o.bin", "again.o.bin")]
    assert a and a == b, (cc, task, mode, len(a), len(b))
    # div has no input flags. inc writes only flags and the private counter.
    source = (d/"lib.s").read_text()
    instrumented, static = DIV.subn(r"\tincq div_count(%rip)\n\1", source)
    assert static > 0
    (d/"count.s").write_text(instrumented)
    (d/"host.c").write_text(HOST)
    run(cc, *FLAGS, "count.s", "host.c", "-o", "count")
    rows = list(GRID) + ([ZERO] if mode in MODES else [])
    data = "".join(f"{n} {r} {w}\n" for n,r,w in rows)
    out = sp.check_output([d/"count"], input=data, text=True)
    stats = {}
    for args, row in zip(rows, out.splitlines(), strict=True):
        n,r,w = args
        result, divisions = map(int,row.split())
        assert result == expected(task,*args)
        if archives:
            assert divisions == predicted(cc, task, mode, *args), (cc, task, mode, args)
        stats.setdefault(n if w else "zero",set()).add(divisions)
    print(cc, task, mode, static, *(str(k)+"="+",".join(map(str,sorted(v))) for k,v in stats.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archived", action="store_true")
    args = parser.parse_args()
    archives = []
    if args.archived:
        for folder in ("first","repeat"):
            info = json.loads((HERE/folder/"builds.json").read_text())
            archives.append({(b["cc"],b["task"],b["mode"]): b for b in info["builds"]})
    for key in targets():
        if key[-1] in (*MODES,*REFS):
            with TemporaryDirectory() as work:
                count(Path(work),*key,archives)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
