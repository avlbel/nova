"""B4 field stores and lengths on temporary UTF-8 views."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import random
import resource
import signal
import tempfile

import arithmetic_check as probe
import arithmetic_host as host
import emit_check
import store_check as memory
import verify as v

SOURCE = """struct Item{value:usize
tag:usize}
fn run(a:&mut Array<Item>,s:String,i:usize,j:usize,lo:usize,hi:usize,flag:bool)->usize{
    var t=Item{value:0,tag:1}
    t.value=s.slice_bytes(lo,hi).len
    t.tag=s.slice_bytes(lo,hi).byte_len
    if flag {
        a[i].value=a[j].value+t.value
        a[j].tag=t.tag
    } else {
        a[j].tag=t.tag
        a[i].value=a[i].value+t.value
    }
    return a[i].value
}"""

DRIVER = r"""
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
_Static_assert(sizeof(S_Item)==2*sizeof(size_t),"two fields");
int main(int argc,char **argv){
    if(argc!=9) return 2;
    int fd=open(argv[1],O_RDWR);
    if(fd<0) return 3;
    S_Item *p=mmap(NULL,9*sizeof(size_t),PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    if(p==MAP_FAILED || close(fd)) return 4;
    size_t x[7];
    for(int i=0;i<7;i++) x[i]=strtoull(argv[i+2],NULL,10);
    if(x[0]>4 || x[1]>1) return 5;
    Array_0_Item array={.data=x[0]?p:NULL,.len=x[0]};
    const uint8_t bytes[]={65,208,175,240,159,153,130};
    NString s={x[1]?bytes:NULL,x[1]?sizeof(bytes):0};
    size_t answer=fn_run(&array,s,x[2],x[3],x[4],x[5],x[6]);
    if(array.len!=x[0] || array.data!=(x[0]?p:NULL)) return 6;
    printf("%zu\n",answer);
    return munmap(p,9*sizeof(size_t))?7:0;
}
"""


def expected(n, text, i, j, lo, hi, flag):
    state = memory.DATA.copy()
    data = "AЯ🙂".encode() if text else b""

    def at(index, site):
        if index >= n:
            raise probe.Trap(site, "index out of range")
        return index * 2

    try:
        if lo > hi or hi > len(data):
            raise probe.Trap("5:13", "string slice bounds")
        try:
            data[:lo].decode()
            count = len(data[lo:hi].decode())
        except UnicodeDecodeError:
            raise probe.Trap("5:13", "UTF-8 boundary") from None
        if flag:
            val = probe.arithmetic("usize", "+", state[at(j, "8:20")], count, "8:20")
            state[at(i, "8:9")] = val
            state[2 * j + 1] = hi - lo
        else:
            state[at(j, "11:9") + 1] = hi - lo
            val = probe.arithmetic("usize", "+", state[at(i, "12:20")], count, "12:20")
            state[2 * i] = val
        result = (0, f"{val}\n".encode(), b"")
    except probe.Trap as exc:
        pos, why = exc.args
        result = (-signal.SIGABRT, b"", f"{pos}: Nova trap: {why}\n".encode())
    return result, memory.PACK.pack(*state)


def admission(exe, smoke):
    counts = Counter()
    prefix = """struct A{x:usize
flag:bool}
struct B{y:usize
flag:i32}
fn f(a:A,b:B,items:&mut Array<A>,other:&Array<B>,s:String,i:usize)->usize{
    let frozen=a
    var u=a
    var v=b
"""
    bases = [
        "a",
        "b",
        "u",
        "v",
        "frozen",
        "items",
        "other",
        "items[i]",
        "other[0]",
        "items[true]",
        "s",
        "i",
        "unknown",
    ]
    if smoke:
        bases = ["a", "u", "items[i]", "other[0]"]
    for name, field, value in product(
        bases,
        ["x", "y", "flag", "len", "unknown"],
        [
            "i",
            "true",
            "-1",
            "v.flag",
            "u.flag",
            "s.len",
            "a",
            "items[0]",
            "s.slice_bytes(0,i).len",
        ],
    ):
        src = prefix + f"    {name}.{field}={value}\n    return 0\n}}"
        try:
            v.check(src)
            ok = True
        except v.Error:
            ok = False
        emit_check.compile_source(exe, src, ok)
        counts[ok] += 1
    for expr in [
        "s.slice_bytes(0,true).len",
        "s.slice_bytes().len",
        "s.slice_bytes(0,0).other",
        "s.byte(0).len",
        "s.slice_bytes(0,0).len.len",
        "s.slice_bytes(0,missing).len",
        "s.slice_bytes(0,0).byte_len(0)",
        "items[i].x.y",
        "u.missing",
        "s.slice_bytes(0,0).byte_len+false",
        "s.slice_bytes(0,0).len+s.slice_bytes(0,false).len",
    ]:
        emit_check.compile_source(exe, prefix + "return " + expr + "}", False)
    for stmt in [
        "items[i].x.y=0",
        "s.slice_bytes(0,i).len=1",
        "items.len=0",
        "u.x=items[i]",
        "items[i].flag=0",
        "a.x=1",
        "v.y=true",
    ]:
        emit_check.compile_source(exe, prefix + stmt + "\nreturn 0}", False)
    assert counts[True] and counts[False]
    print("place shapes", dict(counts), flush=True)


def directed(root, exe, cc, san, smoke):
    raw = emit_check.compile_source(exe, SOURCE)
    assert raw == emit_check.compile_source(exe, SOURCE, cap=len(raw))
    emit_check.compile_source(exe, SOURCE, False, len(raw) - 1)
    units = []
    for i, program in enumerate((v.check(SOURCE), host.READER_PREAMBLE + raw)):
        unit = probe.build(root, cc, program + DRIVER, san)
        units.append(unit.rename(root / f"place{i}"))
    offsets = [0, 1, 2, 3, probe.MAX]
    slices = [
        (0, 0),
        (0, 1),
        (1, 3),
        (3, 7),
        (0, 7),
        (2, 2),
        (0, 5),
        (3, 1),
        (7, 8),
        (0, probe.MAX),
    ]
    cases = [
        (n, text, i, j, lo, hi, flag)
        for n, text, i, j, (lo, hi), flag in product(
            range(5), range(2), offsets, offsets, slices, range(2)
        )
    ]
    if smoke:
        cases = random.Random(274).sample(cases, 120) + [
            (4, 1, 0, 1, 0, 7, 0),
            (4, 1, 2, 3, 0, 7, 1),
            (0, 1, 0, 0, 2, 2, 1),
        ]
    counts = Counter()
    digest = sha256(SOURCE.encode())
    for case in cases:
        oracle = expected(*case)
        for unit in units:
            got = memory.observe(unit, root / "memory", case)
            assert got == oracle, (unit, case, got, oracle)
        counts[oracle[0][2].decode().strip() or "ok"] += 1
        digest.update(repr((case, got)).encode())
    if not smoke:
        assert len(counts) == 9, counts
    print("places", cc, san, len(cases), dict(counts), digest.hexdigest(), flush=True)


def coverage(root, exe, cc, san):
    from call_parts import call_module
    from compiler01 import Compiler
    from order_ref import dependencies
    import order_check

    prior = root / "push"
    host.build(prior, cc, san, push=True)
    emit_check.compile_source(prior, SOURCE, False)
    for src in [order_check.program(), emit_check.program()]:

        def choose(stage):
            return call_module(
                src,
                stage,
                readers=True,
                stores=True,
                procedures=True,
                input_limit=emit_check.PUSH_INPUT,
            )

        old, _ = choose(prior)
        new, code = choose(exe)
        assert old.keys() <= new.keys()
        compiler = Compiler(src)
        left = compiler.fns.keys() - new.keys()
        print(
            "coverage",
            len(old),
            len(new),
            len(code),
            *sorted(new.keys() - old.keys()),
            flush=True,
        )
        for name in sorted(left):
            print(
                "remaining",
                name,
                *sorted(set(dependencies(compiler.fns[name][3])) & left),
                flush=True,
            )


if __name__ == "__main__":
    opt = ArgumentParser()
    opt.add_argument("--cc", choices=["gcc", "clang"], default="gcc")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--smoke", action="store_true")
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        exe = root / "emit"
        host.build(exe, args.cc, args.sanitize, places=True)
        if not args.smoke:
            coverage(root, exe, args.cc, args.sanitize)
        admission(exe, args.smoke)
        directed(root, exe, args.cc, args.sanitize, args.smoke)
        print("places ok")
