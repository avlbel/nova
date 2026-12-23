"""B4 append to borrowed array frames, including observation after SIGABRT."""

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
from compiler01 import Compiler

SOURCE = """struct Item{v:i32
flag:bool}
fn run(x:&mut Array<usize>,i:usize,j:usize,n:usize,flag:bool)->usize{
    if flag {
        x.push(x[i]+n)
    } else {
        x.push(x.len)
    }
    x.push(read(&x,j))
    return x.len
}
fn read(x:&Array<usize>,j:usize)->usize{return x[j]}
fn extra(items:&mut Array<Item>,flags:&mut Array<bool>,nums:&mut Array<i32>){
    nums.push(-1)
    flags.push(nums[0]<0)
    items.push(Item{flag:flags[0],v:nums[0]})
    items.push(items[0])
}"""

DRIVER = r"""
#include <fcntl.h>
#include <sys/mman.h>
#include <unistd.h>
typedef struct {NStack stack; Array_0_usize array; size_t cells[9];} State;
_Static_assert(sizeof(State)==18*sizeof(uint64_t),"LP64");
int main(int argc,char **argv){
    if(argc!=10) return 2;
    S_Item items[2]={{0,false},{0,false}};
    bool flags[1]={false};
    int32_t nums[1]={0};
    NStack sa={items,0,0,2}, sb={flags,0,0,1}, sc={nums,0,0,1};
    Array_0_Item a={enter_frame(&sa),0,items};
    Array_0_bool b={enter_frame(&sb),0,flags};
    Array_0_i32 c={enter_frame(&sc),0,nums};
    fn_extra(&a,&b,&c);
    if(a.len!=2 || b.len!=1 || c.len!=1 || sa.top!=2 || sb.top!=1 || sc.top!=1 ||
       nums[0]!=-1 || !flags[0] || items[0].f_v!=-1 || !items[0].f_flag ||
       items[1].f_v!=-1 || !items[1].f_flag) return 3;
    leave_frame(&a.frame);leave_frame(&b.frame);leave_frame(&c.frame);
    if(sa.top||sb.top||sc.top||sa.depth||sb.depth||sc.depth) return 4;
    int fd=open(argv[1],O_RDWR);
    if(fd<0) return 5;
    State *p=mmap(NULL,sizeof(*p),PROT_READ|PROT_WRITE,MAP_SHARED,fd,0);
    if(p==MAP_FAILED || close(fd)) return 6;
    size_t x[8];
    for(int i=0;i<8;i++) x[i]=strtoull(argv[i+2],NULL,10);
    size_t mark=x[0], len=x[1], room=x[2];
    if(mark>2 || room>5 || len>room || x[7]>1) return 7;
    p->stack=(NStack){p->cells,mark,1,mark+room};
    p->array=(Array_0_usize){enter_frame(&p->stack),len,p->cells+mark};
    p->stack.top+=len;
    if(x[7]) (void)enter_frame(&p->stack);
    size_t result=fn_run(&p->array,x[3],x[4],x[5],x[6]);
    if(p->array.data!=p->cells+mark || p->array.frame.stack!=&p->stack ||
       p->stack.data!=p->cells) return 8;
    printf("%zu\n",result);
    return munmap(p,sizeof(*p))?9:0;
}
"""

DATA = [2, probe.MAX, 1, 0, 4, probe.MAX, 17, 71, 22]
PACK = struct.Struct("=18Q")


def observe(unit, path, case):
    path.write_bytes(PACK.pack(*([0] * 9 + DATA)))
    got = probe.observe(unit, [str(path), *map(str, case)])
    raw = PACK.unpack(path.read_bytes())
    # Omit only process-local pointers in NStack, NFrame and the descriptor.
    return got, raw[1:4] + raw[5:8] + raw[9:]


def expected(mark, n, room, i, j, plus, flag, covered):
    state = DATA.copy()

    def read(index, site):
        if index >= n:
            raise probe.Trap(site, "index out of range")
        return state[mark + index]

    def append(value, site):
        nonlocal n
        if covered:
            raise probe.Trap(site, "covered stack frame")
        if n == room:
            raise probe.Trap(site, "stack capacity")
        state[mark + n] = value
        n += 1

    try:
        if flag:
            append(probe.arithmetic("usize", "+", read(i, "5:16"), plus, "5:16"), "5:9")
        else:
            append(n, "7:9")
        append(read(j, "12:48"), "9:5")
        outcome = (0, f"{n}\n".encode(), b"")
    except probe.Trap as exc:
        pos, why = exc.args
        outcome = (-signal.SIGABRT, b"", f"{pos}: Nova trap: {why}\n".encode())
    return outcome, (mark + n, 2 + covered, mark + room, mark, 2, n, *state)


def admission(exe, smoke):
    counts = Counter()
    digest = sha256()
    types = ["usize", "bool", "i32", "Item", "Other"]
    if smoke:
        types = types[-2:]
    for t, u, ref, item in product(
        types,
        types,
        ["&", "&mut "],
        [
            "b[0]",
            "0",
            "true",
            "x[0]",
            "x.len",
            "Item{v:1}",
            "Other{v:1}",
            "x",
            "&x",
            "x[true]",
        ],
    ):
        src = f"""struct Item{{v:usize}}
struct Other{{v:usize}}
fn use(x:{ref}Array<{t}>,b:&Array<{u}>){{
 x.push({item})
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
    prefix = """fn g(a:&mut Array<usize>)->usize{a.push(0)
return 0}
fn f(x:&mut Array<usize>,y:&mut Array<usize>){"""
    for item in [
        "x.push(g(&mut y))",
        "(x).push((x.len))",
        "x.push(y[g(&mut y)])",
        "x.push(g(&mut x))",
        "x.push(y[g(&mut x)])",
        "x.push(x.push(0))",
        "x.push()",
        "x.push(0,0)",
        "x.push(0)(1)",
        "x.push(0).push(1)",
        "x.push(0)+1",
        "x.push(0)=1",
        "x[0].push(0)",
        "x.len.push(1)",
        "x.push(0)\nx.push(true)",
        "let a=x.push(1)",
        "z.push(1)",
        "x.append(0)",
        "x.push(&mut x)",
        "x.push(unknown())",
    ]:
        src = prefix + item + "}"
        try:
            v.check(src)
            ok = True
        except v.Error:
            ok = False
        emit_check.compile_source(exe, src, ok)
    for item in ["x.truncate(0)", "x.remove(0)"]:
        Compiler(prefix + item + "}").build(library=True)
        emit_check.compile_source(exe, prefix + item + "}", False)
    print("push shapes", dict(counts), digest.hexdigest(), flush=True)


def directed(root, exe, cc, san, smoke):
    raw = emit_check.compile_source(exe, SOURCE)
    assert raw == emit_check.compile_source(exe, SOURCE, cap=len(raw))
    emit_check.compile_source(exe, SOURCE, False, len(raw) - 1)
    units = []
    for i, program in enumerate((v.check(SOURCE), host.READER_PREAMBLE + raw)):
        unit = probe.build(root, cc, program + DRIVER, san)
        units.append(unit.rename(root / f"push{i}"))
    cases = [
        row
        for row in product(
            [0, 2],
            range(4),
            range(6),
            [0, 2, probe.MAX],
            [0, 1, 3, probe.MAX],
            [0, probe.MAX],
            range(2),
            range(2),
        )
        if row[1] <= row[2]
    ]
    if smoke:
        cases = random.Random(274).sample(cases, 120) + [
            (0, 0, 0, 0, 0, 0, 0, 0),
            (2, 0, 2, 0, 0, 0, 0, 0),
            (0, 0, 0, 0, 0, 0, 0, 1),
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
        assert len(counts) == 9, counts
    print("push", cc, san, len(cases), dict(counts), digest.hexdigest(), flush=True)


def coverage(root, exe, cc, san):
    from call_parts import call_module
    import order_check

    prior = root / "procedures"
    host.build(prior, cc, san, procedures=True)
    emit_check.compile_source(prior, SOURCE, False)
    small = "fn yes()->usize{return 1}"
    for n in [65536, 65537, emit_check.PUSH_INPUT, emit_check.PUSH_INPUT + 1]:
        emit_check.compile_source(prior, small.ljust(n), n <= 65536)
        emit_check.compile_source(exe, small.ljust(n), n <= emit_check.PUSH_INPUT)
    for src in [order_check.program(), emit_check.program()]:
        old, _ = call_module(src, prior, readers=True, stores=True, procedures=True)
        new, code = call_module(
            src,
            exe,
            readers=True,
            stores=True,
            procedures=True,
            input_limit=emit_check.PUSH_INPUT,
        )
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
        host.build(exe, args.cc, args.sanitize, push=True)
        if not args.smoke:
            coverage(root, exe, args.cc, args.sanitize)
        admission(exe, args.smoke)
        directed(root, exe, args.cc, args.sanitize, args.smoke)
        print("push ok")
