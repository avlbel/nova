"""Independent bounds, ABI and alias tests for B4's immutable Array parameters."""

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
import verify as v

SOURCE = """struct Item { key:usize
flag:bool }
fn read(items:&Array<Item>,order:&Array<usize>,again:&Array<usize>,a:usize,b:usize,skip:bool)->usize{
    if skip && (a>=order.len || !@items[@order[a]].flag) {return 1}
    let x=@items[@order[a]].key
    let y=@items[@again[b]].key
    return @x+y
}
fn checked(xs:&Array<i32>,f:&Array<bool>,j:usize)->i32{
    if f[j] {return xs[j]}
    return 0
}"""

VALUES = [(1, True), (probe.MAX, False), (2, True), (0, False)]
ORDER = [2, 0, 1, 3, 4, probe.MAX]


def shape(exe, smoke):
    counts = Counter()
    digest = sha256()
    for element, expr, ty in product(
        ["i32", "usize", "bool", "Item"] if not smoke else ["usize", "Item"],
        [
            "xs.len",
            "xs.len+1",
            "xs.byte_len",
            "xs[i]",
            "xs[1]",
            "xs[18446744073709551615]",
            "xs[i].key",
            "xs[i].flag",
            "xs[i].bad",
            "xs[i].len",
            "xs[i][0]",
            "xs[-1]",
            "xs[j]",
            "xs[true]",
            "xs[i+1]",
            "i[i]",
            "xs[xs[i]]",
            "xs[missing]",
            "xs==xs",
            "xs[i]==xs[i]",
            "xs[i] && false",
            "xs[i].flag && xs[i+1].flag",
        ],
        ["i32", "usize", "bool", "Item"] if not smoke else ["bool", "usize"],
    ):
        src = f"""struct Item{{key:usize
flag:bool}}
fn f(xs:&Array<{element}>,i:usize,j:i32)->{ty}{{return {expr}}}"""
        try:
            v.check(src)
            ok = True
        except v.Error:
            ok = False
        code = emit_check.compile_source(exe, src, ok)
        digest.update((src + "\0" + code + "\0").encode())
        counts[ok] += 1
    assert counts[True] and counts[False]
    prefix = "fn r(xs:&Array<usize>)->usize{return xs.len}\n"
    for src in [
        "fn g(xs:&mut Array<usize>)->usize{return xs.len}",
        "fn g(xs:&Array<usize>)->usize{return r(&xs)}",
        "fn g(xs:&Array<usize>)->usize{let alias=&xs\nreturn alias.len}",
    ]:
        v.check(prefix + src)
        emit_check.compile_source(exe, prefix + src, False)
    for src in [
        "fn g()->usize{return r(1)}",
        "fn g(xs:&Array<usize>)->usize{return r(xs[0])}",
        "fn g(xs:&Array<usize>)->usize{return r(xs)}",
        "fn g(xs:&Array<usize>)->usize{xs[0]=1\nreturn 0}",
        "fn g(xs:&Array<usize>)->usize{xs=0\nreturn 0}",
        "fn g(xs:&Array<usize>)->usize{return xs}",
    ]:
        emit_check.compile_source(exe, prefix + src, False)
    print("reader shapes", dict(counts), digest.hexdigest(), flush=True)


DRIVER = r"""
int main(int argc, char **argv){
    if(argc != 6) return 2;
    S_Item items[] = {{1,true},{SIZE_MAX,false},{2,true},{0,false}};
    size_t order[] = {2,0,1,3,4,SIZE_MAX};
    size_t x[5];
    for(int i=0;i<5;i++) x[i]=strtoull(argv[i+1],0,10);
    if(x[0]>4 || x[1]>6) return 2;
    Array_0_Item array = {.data=x[0]?items:NULL, .len=x[0]};
    Array_0_usize indices = {.data=x[1]?order:NULL, .len=x[1]};
    int32_t numbers[] = {-4,8};
    bool flags[] = {true,false};
    Array_0_bool mask = {.data=flags, .len=2};
    Array_0_i32 values = {.data=numbers, .len=1};
    if(fn_checked(&values,&mask,0)!=-4 || fn_checked(&values,&mask,1)!=0) return 3;
    unsigned char before[sizeof(items)+sizeof(order)+sizeof(array)+sizeof(indices)];
    unsigned char after[sizeof(before)];
#define SNAP(dst) do{ \
    memcpy(dst,items,sizeof(items)); \
    memcpy(dst+sizeof(items),order,sizeof(order)); \
    memcpy(dst+sizeof(items)+sizeof(order),&array,sizeof(array)); \
    memcpy(dst+sizeof(items)+sizeof(order)+sizeof(array),&indices,sizeof(indices)); \
}while(0)
    SNAP(before);
    size_t answer=fn_read(&array,&indices,&indices,x[2],x[3],x[4]);
    SNAP(after);
    if(memcmp(before,after,sizeof(before))) return 4;
    printf("%zu\n",answer);
}
"""


def expected(sites, n, m, a, b, skip):
    def lookup(slot, i):
        if i >= m:
            raise probe.Trap(sites[slot + 1], "index out of range")
        if ORDER[i] >= n:
            raise probe.Trap(sites[slot], "index out of range")
        return VALUES[ORDER[i]]

    try:
        if skip and (a >= m or not lookup(0, a)[1]):
            value = 1
        else:
            x = lookup(2, a)[0]
            y = lookup(4, b)[0]
            value = probe.arithmetic("usize", "+", x, y, sites[6])
        return 0, f"{value}\n".encode(), b""
    except probe.Trap as exc:
        at, why = exc.args
        return -signal.SIGABRT, b"", f"{at}: Nova trap: {why}\n".encode()


def directed(root, exe, cc, san, smoke):
    lines = []
    sites = []
    for row, text in enumerate(SOURCE.splitlines(), 1):
        while "@" in text:
            sites.append(f"{row}:{text.index('@') + 1}")
            text = text.replace("@", "", 1)
        lines.append(text)
    src = "\n".join(lines)
    old = v.check(src)
    raw = emit_check.compile_source(exe, src)
    assert emit_check.compile_source(exe, src, cap=len(raw)) == raw
    emit_check.compile_source(exe, src, False, len(raw) - 1)
    # Check all generated types against actual stage-zero declarations,
    # including descriptor fields, then require both signatures in one unit.
    compact = "".join(old.split())
    schemas = [s for s in raw.splitlines() if s.startswith("typedef ")]
    assert len(schemas) == 5 and all("".join(s.split()) in compact for s in schemas)
    signatures = "\n".join(
        line + ";"
        for line in [
            "size_t fn_read(Array_0_Item *,Array_0_usize *,Array_0_usize *,size_t,size_t,bool)",
            "int32_t fn_checked(Array_0_i32 *,Array_0_bool *,size_t)",
        ]
    )
    units = []
    for i, program in enumerate((old, host.READER_PREAMBLE + raw)):
        unit = probe.build(root, cc, program + signatures + "\n" + DRIVER, san)
        units.append(unit.rename(root / f"reader{i}"))
    offsets = [0, 1, 2, 3, 4, 5, 6, probe.MAX]
    cases = list(product(range(5), range(7), offsets, offsets, range(2)))
    if smoke:
        cases = random.Random(3739).sample(cases, 64)
    digest = sha256(src.encode())
    counts = Counter()
    for inputs in cases:
        args = list(map(str, inputs))
        oracle = expected(sites, *inputs)
        for binary in units:
            got = probe.observe(binary, args)
            assert got == oracle, (binary, inputs, oracle, got)
        counts[oracle[2].decode().strip() or "ok"] += 1
        digest.update(repr((args, got)).encode())
    if not smoke:
        # a >= order.len guards the first index, including on an empty input.
        actual = {s.split(": Nova")[0] for s in counts if s != "ok"}
        assert actual == set(sites) - {sites[1]}, (sites, counts)
    print("readers", cc, san, len(cases), dict(counts), digest.hexdigest(), flush=True)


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
        host.build(exe, args.cc, args.sanitize, readers=True)
        if not args.smoke:
            from call_parts import call_module
            import order_check

            before = root / "prior"
            host.build(before, args.cc, args.sanitize, views=True)
            emit_check.compile_source(before, SOURCE.replace("@", ""), False)
            for source in [order_check.program(), emit_check.program()]:
                old, _ = call_module(source, before)
                new, code = call_module(source, exe, readers=True)
                assert old.keys() < new.keys()
                print(
                    "coverage",
                    len(old),
                    len(new),
                    len(code),
                    *sorted(new.keys() - old.keys()),
                )
        shape(exe, args.smoke)
        directed(root, exe, args.cc, args.sanitize, args.smoke)
        print("readers ok")
