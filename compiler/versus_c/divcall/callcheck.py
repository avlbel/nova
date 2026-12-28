"""Paired calls from Nova and direct C callers. Linux LP64, no measurements."""
from argparse import ArgumentParser
from array import array
from collections import Counter
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
import sys
import tempfile

sys.path.insert(1, str(Path(__file__).resolve().parents[2]))
from compiler01 import Compiler

MAX = 2**64 - 1
INDEX = "index out of range"
ZERO = "zero divisor"

SOURCE = """fn tap(a:&mut Array<usize>, word:usize, d:usize, step:usize)->usize {
    a[0]=a[0]+1
    a[1]=word % d
    return word / step
}
fn place(d:usize, old:usize, q:usize, now:usize)->usize {
    let v=(q+now)%d
    return (v+old)%d
}
fn stream(xs:&Array<usize>, a:&mut Array<usize>, out:&mut Array<usize>, limit:usize, step:usize)->usize {
    let radix=limit%18446744073709551615+1
    var i:usize=0
    while i<xs.len {
        out[i]=place(radix,a[1],tap(&mut a,xs[i],radix,step),a[1])
        i=i+1
    }
    return i
}
"""

# Deliberately separate TU. The client knows only the public three signatures.
# For failing calls the parent can observe memory after SIGABRT via a shared fd.
DRIVER = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
_Static_assert(sizeof(size_t)==8,"LP64");
typedef struct {void *data; size_t top, depth, capacity;} NStack;
typedef struct {NStack *stack; size_t mark, level;} NFrame;
typedef struct {NFrame frame; size_t len; size_t *data;} Array;

extern size_t fn_tap(Array *,size_t,size_t,size_t);
extern size_t fn_place(size_t,size_t,size_t,size_t);
extern size_t fn_stream(Array *,Array *,Array *,size_t,size_t);

int main(int argc, char **argv) {
    size_t buf[30], h[6], *cells=buf;
    if (argc==2) {
        cells=mmap(NULL,sizeof buf,PROT_READ|PROT_WRITE,MAP_SHARED,atoi(argv[1]),0);
        if (cells==MAP_FAILED) return 2;
    }
    while (fread(h,sizeof h,1,stdin)==1) {
        if (fread(cells,sizeof buf,1,stdin)!=1) return 3;
        NStack s[3];
        Array a[3];
        for (size_t i=0;i<3;i++) {
            size_t *base=cells+i*10+1, n=h[i+1];
            if (n>8) return 4;
            s[i]=(NStack){base,n,1,n};
            a[i]=(Array){{s+i,0,1},n,base};
        }
        size_t r;
        switch (h[0]) {
        case 0: r=fn_stream(a,a+1,a+2,h[4],h[5]); break;
        case 1: r=fn_tap(a+1,a[0].data[0],h[4],h[5]); break;
        case 2: r=fn_place(h[4],a[1].data[1],a[0].data[0],h[5]); break;
        default: return 5;
        }
        for (size_t i=0;i<3;i++) {
            size_t *base=cells+i*10+1, n=h[i+1];
            if (a[i].frame.stack!=s+i || a[i].frame.mark || a[i].frame.level!=1 ||
                a[i].len!=n || a[i].data!=base || s[i].data!=base ||
                s[i].top!=n || s[i].capacity!=n || s[i].depth!=1) return 6;
        }
        if (fwrite(&r,sizeof r,1,stdout)!=1 || fwrite(cells,sizeof buf,1,stdout)!=1) return 7;
    }
    return feof(stdin) && !ferror(stdin) ? 0 : 8;
}
"""

class Stop(Exception):
    pass


def oracle(op, xs, n, capacity, arg, step, cells):
    """Update a private copy one word at a time, retaining the prefix before a stop."""
    def add(a,b,site):
        if a+b > MAX:
            raise Stop(site, "overflow")
        return a+b

    def tap(x,d):
        if n==0:
            raise Stop("2:10", INDEX)
        cells[11] = add(cells[11],1,"2:10")
        if not d:
            raise Stop("3:10", ZERO)
        if n<2:
            raise Stop("3:5", INDEX)
        cells[12] = x%d
        if not step:
            raise Stop("4:12", ZERO)
        return x//step

    def place(d,old,q,now):
        s = add(q,now,"7:12")
        if not d:
            raise Stop("7:11", ZERO)
        return add(s%d,old,"8:13")%d

    if op==1:
        return tap(xs[0],arg)
    if op==2:
        return place(arg,cells[12],xs[0],step)
    d = 1 if arg==MAX else arg+1
    for i,x in enumerate(xs):
        if n<2:
            raise Stop("14:28", INDEX)
        prior = cells[12]
        q = tap(x,d)
        result = place(d,prior,q,cells[12])
        if i>=capacity:
            raise Stop("14:9", INDEX)
        cells[21+i] = result
    return len(xs)


def vectors():
    # op, inputs, limit or direct divisor, step, count, previous, state len, output len.
    divisors = {k for bit in range(65) for k in range(2**bit-1, 2**bit+2) if 0<k<=MAX}
    for d in sorted(divisors | set(range(1,131)) | {65519,65520}):
        for x in sorted({0, d-1, d, min(MAX,d+1), MAX//d*d, MAX-1, MAX}):
            yield 0, (x,), d-1, MAX, 0, 0, 2, 1
            yield 1, (x,), d, 7, 42, MAX, 2, 0
            yield 2, (x,), d, 0, 0, 0, 2, 0
        yield 0, (3,7,5,0,1,2), d-1, 3, 70, 13, 3, 8
    yield 0, (MAX,1,2), MAX, 1, 0, MAX, 2, 5
    yield 0, (), MAX-1, 0, MAX, MAX, 0, 0

    # Competing traps, including stores before a late failure.
    for n in (0,1,2):
        yield 1, (17,), 0, 0, 0, 13, n, 0
        yield 1, (17,), 5, 0, 0, 13, n, 0
        yield 0, (17,), 4, 0, 0, 13, n, 0
    yield 1, (MAX,), 0, 0, MAX, 0, 2, 0
    yield 2, (MAX,), 0, 1, 0, 0, 2, 0
    yield 2, (MAX,), 0, 0, 0, 0, 2, 0
    yield 2, (MAX-1,), MAX, 0, 0, 2, 2, 0
    yield 0, (1,), 1, 2, 0, MAX, 2, 0
    yield 0, (1,MAX), 1, 1, 0, 0, 2, 1
    yield 0, (1,2), 4, 1, MAX-1, 0, 2, 1
    for n in (0,1,3):
        yield 0, (3,4,5,6), 129, 1, 0, 0, 2, n


def cases():
    commands, answers = array("Q"), array("Q")
    failures = []
    assert commands.itemsize==8 and sys.byteorder=="little"
    for op,xs,d,s,count,prior,n,m in vectors():
        cells = [MAX-j-20 for j in range(30)]
        cells[1:1+len(xs)] = xs
        cells[11:13] = count,prior
        row = [op,len(xs),n,m,d,s,*cells]
        try:
            result = oracle(op,xs,n,m,d,s,cells)
        except Stop as stop:
            failures.append((array("Q",row).tobytes(), array("Q",cells).tobytes(), *stop.args))
        else:
            commands.extend(row)
            answers.extend((result,*cells))
    assert len(answers)//31 == len(commands)//36
    return commands,answers,failures

def build(root,cc,mode,code,san,fallback):
    exe,obj = root/"test",root/"lib.o"
    flags = [cc,"-O3","-march=native","-std=c11"]
    link = []
    wide = mode in ("d78","scale") and not fallback
    if fallback:
        flags += ["-U__SIZEOF_INT128__", "-DFLOW_WIDE=1"]
    if san:
        if cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags += ["-resource-dir",os.environ["CLANG_SAN_RESOURCE"]]
        flags += ["-fsanitize=address,undefined","-fno-sanitize-recover=all"]
        link.append("-no-pie")
    active = sp.check_output([*flags,"-E","-x","c","-"],input=code.encode())
    assert (b"flow_mod(" in active)==wide
    assert (b"nv_flow_1_tap(" in active)==(wide or mode=="clone")
    sp.run([*flags,"-c","-x","c","-","-o",obj],input=code.encode(),check=True)
    symbols = sp.check_output(["nm","-g","--defined-only",obj],text=True)
    exports = {row.split()[-1] for row in symbols.splitlines() if " T " in row}
    assert exports=={"fn_place","fn_tap","fn_stream"}, exports
    if san:
        refs = sp.check_output(["nm","-u",obj])
        assert b"__asan_report_" in refs and b"__ubsan_handle_" in refs, refs
    sp.run([*flags,*link,obj,"-x","c","-","-o",exe],input=DRIVER.encode(),check=True)
    return exe


def check(exe,commands,answers,failures):
    env = dict(os.environ,ASAN_OPTIONS="detect_leaks=0")
    result = sp.run([exe],input=commands.tobytes(),capture_output=True,env=env,timeout=30)
    assert result.returncode==0 and not result.stderr, (result.returncode,result.stderr[:512])
    actual = array("Q",result.stdout)
    assert len(answers)==len(actual)
    for i,(a,b) in enumerate(zip(answers,actual)):
        if a!=b:
            start = i//31*36
            raise AssertionError((commands[start:start+36],i%31,a,b))
    # No signal handler interferes with sanitizers. Failed calls leave their
    # effects in the same words the C driver acquired from its shared mapping.
    with os.fdopen(os.memfd_create("callcheck"),"w+b",buffering=0) as shared:
        fd = shared.fileno()
        for row,expected,site,reason in failures:
            shared.truncate(len(expected))
            p = sp.run([exe,str(fd)],input=row,capture_output=True,env=env,pass_fds=(fd,),timeout=10)
            error = f"{site}: Nova trap: {reason}\n".encode()
            assert (p.returncode,p.stdout,p.stderr)==(-signal.SIGABRT,b"",error), (
                array("Q",row),p.returncode,p.stdout,p.stderr[:512],error)
            observed = os.pread(fd,len(expected),0)
            assert observed==expected, (array("Q",row),array("Q",expected),array("Q",observed))


def audit(san):
    from lower import lower
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    base = Compiler(SOURCE,compact=True)
    original = base.build(True)
    samples = cases()
    totals = Counter(reason for _,_,_,reason in samples[2])
    with tempfile.TemporaryDirectory() as work:
        for mode in ("base","clone","scale","d78"):
            code,report = lower(SOURCE,mode)
            assert report.keys()==base.fns.keys()
            assert all(item["applied"]==(name=="stream" and mode!="base")
                       for name,item in report.items()), report
            if mode=="base":
                assert code==original
            else:
                assert base.done["tap"] in code and base.done["place"] in code
                assert code!=original
            for fallback in ((False,True) if mode in ("scale","d78") else (False,)):
                for cc in ("gcc","clang"):
                    exe = build(Path(work),cc,mode,code,san,fallback)
                    check(exe,*samples)
                    print(cc,mode,"fallback",fallback,"san",san,"returns",len(samples[1])//31,
                          "traps",dict(totals),flush=True)


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("--sanitize",action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    audit(args.sanitize)
