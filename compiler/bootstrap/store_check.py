"""B4 exclusive array stores with a shared mapping observable after SIGABRT."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import random
import resource
import signal
import struct
import tempfile

import arithmetic_check as probe
import arithmetic_host as host
import emit_check
import verify as v


SOURCE = """struct Item { value:i32
marked:bool }
fn run(out:&mut Array<usize>,other:&Array<usize>,i:usize,j:usize,k:usize,flag:bool)->usize{
    if flag {
        out[other[i]]=out[j]+other[k]
    } else {
        out[i]=out[j]+out[k]
    }
    return out[0]
}
fn record(items:&mut Array<Item>,i:usize,j:usize)->i32{
    items[i]=items[j]
    return items[i].value
}
fn toggle(mask:&mut Array<bool>,words:&mut Array<i32>,a:usize)->i32{
    var i:usize=0
    while i<mask.len {
        mask[i]=!mask[i]
        if mask[i] { words[i]=words[i]-1 }
        i=i+1
    }
    return words[a]
}"""

DRIVER_HEAD = r"""
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
int main(int argc, char **argv){
    if(argc != 8) return 2;
"""
EXTRA_CHECKS = r"""    S_Item items[] = {{-3,true},{7,false}};
    Array_0_Item array = {.data=items, .len=2};
    if(fn_record(&array,1,0)!=-3 || !items[1].f_marked) return 3;
    int32_t words[]={0,-4,9};
    bool mask[]={true,false,false};
    Array_0_i32 data={.data=words,.len=3};
    Array_0_bool flags={.data=mask,.len=2};
    if(fn_toggle(&flags,&data,1)!=-5 || mask[0] || !mask[1] || mask[2] ||
       words[0] || words[2]!=9) return 4;
"""
DRIVER_BODY = r"""    int fd=open(argv[1],O_RDWR);
    if(fd<0) return 5;
    size_t *p=mmap(NULL,9*sizeof(*p),PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    if(p==MAP_FAILED || close(fd)) return 6;
    size_t x[6];
    for(int i=0;i<6;i++) x[i]=strtoull(argv[i+2],NULL,10);
    if(x[0]>4 || x[1]>3) return 7;
    Array_0_usize out={.data=x[0]?p+1:NULL,.len=x[0]};
    Array_0_usize other={.data=x[1]?p+5:NULL,.len=x[1]};
    size_t value=fn_run(&out,&other,x[2],x[3],x[4],x[5]);
    if(out.len!=x[0] || out.data!=(x[0]?p+1:NULL) || other.len!=x[1] ||
       other.data!=(x[1]?p+5:NULL)) return 8;
    printf("%zu\n",value);
    return munmap(p,9*sizeof(*p))?9:0;
}
"""

DRIVER = DRIVER_HEAD + EXTRA_CHECKS + DRIVER_BODY

DATA = [73, 0, 1, 2, probe.MAX, 2, 0, probe.MAX, 17]
PACK = struct.Struct("=9Q")


def expected(n, m, i, j, k, flag):
    state = DATA.copy()

    def at(pos, index, limit):
        if index >= limit:
            raise probe.Trap(pos, "index out of range")
        return index

    try:
        if flag:
            a = state[1 + at("5:23", j, n)]
            b = state[5 + at("5:30", k, m)]
            value = probe.arithmetic("usize", "+", a, b, "5:23")
            dest = at("5:9", state[5 + at("5:13", i, m)], n)
        else:
            a = state[1 + at("7:16", j, n)]
            b = state[1 + at("7:23", k, n)]
            value = probe.arithmetic("usize", "+", a, b, "7:16")
            dest = at("7:9", i, n)
        state[1 + dest] = value
        observation = (0, f"{state[1]}\n".encode(), b"")
    except probe.Trap as exc:
        pos, why = exc.args
        observation = (-signal.SIGABRT, b"", f"{pos}: Nova trap: {why}\n".encode())
    return observation, PACK.pack(*state)


def observe(unit, path, case):
    path.write_bytes(PACK.pack(*DATA))
    got = probe.observe(unit, [str(path), *map(str, case)])
    return got, path.read_bytes()


def check_mapped(root, cc, san, smoke, label, source, driver, expected, raw):
    units = []
    for i, program in enumerate((v.check(source), host.READER_PREAMBLE + raw)):
        unit = probe.build(root, cc, program + driver, san)
        units.append(unit.rename(root / f"{label}{i}"))
    offsets = [0, 1, 2, 3, probe.MAX]
    cases = list(product(range(5), range(4), offsets, offsets, offsets, range(2)))
    if smoke:
        cases = random.Random(437).sample(cases, 120) + [
            (4, 3, 0, 1, 2, 0),
            (0, 0, 0, 0, 0, 1),
            (4, 3, 0, 3, 1, 0),
        ]
    counts = Counter()
    changed = Counter()
    digest = sha256(source.encode())
    for case in cases:
        oracle = expected(*case)
        for unit in units:
            got = observe(unit, root / "memory", case)
            assert got == oracle, (unit, case, got, oracle)
        counts[oracle[0][2].decode().strip() or "ok"] += 1
        if oracle[0][0]:
            changed[
                sum(x != y for x, y in zip(DATA, PACK.unpack(oracle[1]), strict=True))
            ] += 1
        digest.update(repr((case, got)).encode())
    if not smoke:
        assert set(changed) >= {0, 1, 2}, changed
    print(
        label,
        cc,
        san,
        len(cases),
        dict(counts),
        dict(changed),
        digest.hexdigest(),
        flush=True,
    )


def directed(root, exe, cc, san, smoke):
    raw = emit_check.compile_source(exe, SOURCE)
    assert raw == emit_check.compile_source(exe, SOURCE, cap=len(raw))
    emit_check.compile_source(exe, SOURCE, False, len(raw) - 1)
    emit_check.compile_source(
        exe, SOURCE + "\nfn bad(a:&Array<i32>)->i32{a[0]=1\nreturn 0}", False
    )
    assert raw.count("*data;} Array_0_usize;") == 1
    units = []
    for i, program in enumerate((v.check(SOURCE), host.READER_PREAMBLE + raw)):
        unit = probe.build(root, cc, program + DRIVER, san)
        units.append(unit.rename(root / f"store{i}"))
    offsets = [0, 1, 2, 3, 4, probe.MAX]
    cases = list(product(range(5), range(4), offsets, offsets, offsets, range(2)))
    if smoke:
        cases = random.Random(437).sample(cases, 120) + [
            (4, 3, 0, 1, 2, 0),
            (0, 0, 0, 0, 0, 1),
            (4, 3, 0, 3, 1, 0),
        ]
    counts = Counter()
    digest = sha256(SOURCE.encode())
    for case in cases:
        oracle = expected(*case)
        for unit in units:
            got = observe(unit, root / "memory", case)
            assert got == oracle, (unit, case, got, oracle)
        counts[oracle[0][2].decode().strip() or "ok"] += 1
        digest.update(repr((case, got)).encode())
    if not smoke:
        assert len(counts) == 10, counts
    print("stores", cc, san, len(cases), dict(counts), digest.hexdigest(), flush=True)


def admission(exe, smoke):
    counts = Counter()
    digest = sha256()
    types = ["usize", "bool", "i32", "Item", "Other"]
    if smoke:
        types = types[-2:]
    for t, u, ref, i in product(
        types,
        types,
        ["&", "&mut "],
        ["0", "n", "flag", "-1", "a.len", "b.len", "n+1", "a[0]", "missing"],
    ):
        src = f"""struct Item{{x:usize}}
struct Other{{x:usize}}
fn use(a:{ref}Array<{t}>,b:&Array<{u}>,n:usize,flag:bool)->usize{{
 a[{i}]=b[n]
 return n
}}"""
        try:
            v.check(src)
            ok = True
        except v.Error:
            ok = False
        code = emit_check.compile_source(exe, src, ok)
        digest.update((src + "\0" + code + "\0").encode())
        counts[ok] += 1
    assert counts[True] and counts[False]
    prefix = "fn lenof(xs:&Array<usize>)->usize{return xs.len}\n"
    for stmt in [
        "a=1",
        "a=b",
        "a.len=1",
        "b[0]=1",
        "a[0]=a",
        "a[0]=&a",
        "a[0]=lenof(a)",
        "a[0]=false",
        "a[0]=missing",
        "a[0][1]=1",
        "a[0].x=0",
        "a[true]=0",
        "a[0]=lenof(&a)",
        "let r=&mut a",
        "a[0]=lenof(&mut a)",
        "a[0]=lenof(a[1])",
        "a[0]=lenof(&a[1])",
        "a[0]=lenof(b)+(&a)",
        "lenof(b)=0",
        "a[0]+1=0",
        "a[0]=1\nb[0]=2",
    ]:
        src = (
            prefix
            + f"fn f(a:&mut Array<usize>,b:&Array<usize>)->usize{{{stmt}\nreturn 0}}"
        )
        emit_check.compile_source(exe, src, False)
    print("store shapes", dict(counts), digest.hexdigest(), flush=True)


def coverage(root, exe, cc, san):
    from call_parts import call_module
    import order_check

    prior = root / "forward"
    host.build(prior, cc, san, forward=True)
    emit_check.compile_source(prior, SOURCE, False)
    for src in [order_check.program(), emit_check.program()]:
        old, _ = call_module(src, prior, readers=True)
        new, code = call_module(src, exe, readers=True, stores=True)
        assert old.keys() <= new.keys()
        print(
            "coverage",
            len(old),
            len(new),
            len(code),
            *sorted(new.keys() - old.keys()),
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
        host.build(exe, args.cc, args.sanitize, stores=True)
        if not args.smoke:
            coverage(root, exe, args.cc, args.sanitize)
        admission(exe, args.smoke)
        directed(root, exe, args.cc, args.sanitize, args.smoke)
        print("stores ok")
