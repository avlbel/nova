"""Borrowed UTF-8 views. Compare standalone, Python C11 and a byte-level model."""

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
from compiler01 import Compiler


def admission(exe, smoke):
    counts = Counter()
    digest = sha256()
    for obj, method, args, result in product(
        ["s", "n", "bad"] if not smoke else ["s", "n"],
        ["byte", "slice_bytes", "other"] if not smoke else ["byte", "slice_bytes"],
        ["", "n", "a", "s", "n,n", "n,a", "0,1", "n,n,n", "s.byte(n)", "n+1"],
        ["usize", "String", "i32", "bool"] if not smoke else ["usize", "String"],
    ):
        src = f"""fn f(s:String,n:usize,a:i32)->bool{{
    let t:{result}={obj}.{method}({args})
    return true
}}
fn byte(i:usize)->usize{{return i+1}}"""
        try:
            v.check(src)
            ok = True
        except v.Error:
            ok = False
        code = emit_check.compile_source(exe, src, ok)
        counts[ok] += 1
        digest.update((src + "\0" + code + "\0").encode())
    assert all([counts[True], counts[False]])
    for expr in [
        "s.slice(0,0)",
        "s.slice_bytes(0,1).slice_bytes(0,0)",
        '"a".slice_bytes(0,1)',
    ]:
        src = "fn f(s:String)->bool{return " + expr + '==""}'
        Compiler(src).build(library=True)
        emit_check.compile_source(exe, src, False)
    print("view shapes", dict(counts), digest.hexdigest(), flush=True)


MARKED = """fn apply(s:String,lo:usize,hi:usize,at:usize,mode:usize)->usize{
    if mode==1 && hi>0 && @s.byte(at)!=0 {return 1}
    if mode==2 {
        let q=@s.slice_bytes(@lo+1,@hi/at)
        return q.len
    }
    let piece=@s.slice_bytes(lo,hi)
    var code=piece.len*256 + piece.byte_len*65536
    if mode==0 {code=code+@piece.byte(at)}
    if equal(piece,s) {code=code+16777216}
    return code
}
fn equal(a:String,b:String)->bool{return a==b}"""

WORDS = ["", "\0", "x", "Ж", "Жa", "字", "🙂", "a\0b", "e\u0301", "aЖ字🙂z"]


def expected(sites, word, lo, hi, at, mode):
    raw = WORDS[word].encode()

    def trap(index, why):
        msg = f"{sites[index]}: Nova trap: {why}\n"
        return -signal.SIGABRT, b"", msg.encode()

    def answer(value):
        return 0, f"{value}\n".encode(), b""

    if mode == 1 and hi:
        if at >= len(raw):
            return trap(0, "index out of range")
        if raw[at]:
            return answer(1)
    if mode == 2:
        if lo == probe.MAX:
            return trap(2, "overflow")
        if at == 0:
            return trap(3, "zero divisor")
        lo += 1
        hi //= at
    if lo > hi or hi > len(raw):
        return trap(1 if mode == 2 else 4, "string slice bounds")
    try:
        # Empty ranges in the middle of a character must fail too.
        raw[:lo].decode()
        raw[:hi].decode()
    except UnicodeDecodeError:
        return trap(1 if mode == 2 else 4, "UTF-8 boundary")
    view = raw[lo:hi]
    n = len(view.decode())
    if mode == 2:
        return answer(n)
    if not mode and at >= len(view):
        return trap(5, "index out of range")
    return answer(
        n * 256
        + len(view) * 65536
        + (view[at] if not mode else 0)
        + (16777216 if view == raw else 0)
    )


def inputs():
    for word, value in enumerate(WORDS):
        n = len(value.encode())
        offsets = [*range(n + 2), probe.MAX]
        for lo, hi in product(offsets, repeat=2):
            for mode in [0, 1, 2, 3]:
                for at in sorted({0, 1, n, probe.MAX}):
                    yield word, lo, hi, at, mode


def directed(root, exe, cc, san, smoke):
    lines = []
    sites = []
    for row, text in enumerate(MARKED.splitlines(), 1):
        while "@" in text:
            sites.append(f"{row}:{text.index('@') + 1}")
            text = text.replace("@", "", 1)
        lines.append(text)
    src = "\n".join(lines)
    main = (
        """
#include <stdio.h>
#include <stdlib.h>
int main(int argc,char **argv){
    NString words[]={"""
        + ",".join(map(emit_check.c_string, WORDS))
        + """};
    if(argc!=6)return 2;
    size_t x[5];
    for(int i=0;i<5;i++) x[i]=strtoull(argv[i+1],0,10);
    printf("%zu\\n",fn_apply(words[x[0]],x[1],x[2],x[3],x[4]));
}
"""
    )
    raw = emit_check.compile_source(exe, src)
    ref = probe.build(root, cc, v.check(src) + main, san).rename(root / "base")
    program = probe.build(root, cc, host.VIEW_PREAMBLE + raw + main, san)
    assert emit_check.compile_source(exe, src, cap=len(raw)) == raw
    emit_check.compile_source(exe, src, False, len(raw) - 1)
    emit_check.compile_source(
        exe, src + "\nfn bad(s:String)->usize{return s.byte(s)}", False
    )
    cases = list(inputs())
    if smoke:
        cases = random.Random(3701).sample(cases, 80)
    digest = sha256(src.encode())
    counts = Counter()
    for values in cases:
        args = list(map(str, values))
        oracle = expected(sites, *values)
        for binary in (program, ref):
            got = probe.observe(binary, args)
            assert got == oracle, (binary, values, oracle, got)
        counts[oracle[2].decode().strip() or "ok"] += 1
        digest.update(repr((args, got)).encode())
    if not smoke:
        assert set(sites) <= {s.split(": Nova")[0] for s in counts}, (sites, counts)
    print("views", cc, san, len(cases), dict(counts), digest.hexdigest(), flush=True)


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
        host.build(exe, args.cc, args.sanitize, views=True)
        if not args.smoke:
            from call_parts import call_module
            import order_check

            before = root / "prior"
            host.build(before, args.cc, args.sanitize, calls=True)
            for s in ["s.byte(0)", "s.slice_bytes(0,0)", "s.byte_len", "s.len"]:
                src = f"fn f(s:String)->bool{{return {s}=={s}}}"
                emit_check.compile_source(before, src, False)
                emit_check.compile_source(exe, src)
            for source in [order_check.program(), emit_check.program()]:
                old, _ = call_module(source, before)
                new, code = call_module(source, exe)
                assert old.keys() < new.keys()
                print(
                    "coverage",
                    len(old),
                    len(new),
                    len(code),
                    *sorted(new.keys() - old.keys()),
                )
        admission(exe, args.smoke)
        directed(root, exe, args.cc, args.sanitize, args.smoke)
        print("views ok")
