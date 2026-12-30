"""Independent check of old-field capture and overlapping post-dispatch conditions."""
from itertools import product
from pathlib import Path
import struct
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent/d) for d in ("group","profile")]
import combined
from prepare import CC, CHECK_ENV, flags, run
from model import digest

PROGRAM = """struct Tally {
    thin: usize
    band: usize
    large: usize
    eights: usize
    other: usize
    span: usize
    starts: usize
    longest: usize
    prior: usize
}

fn advance(old: Tally) -> Tally {
    var s = old
    if s.span == 0 { s.starts = s.starts + 1 }
    s.span = s.span + 1
    if s.span > s.longest { s.longest = s.span }
    return s
}

fn clear(old: Tally) -> Tally {
    var s = old
    s.span = 0
    return s
}

fn keep(old: Tally, length: usize) -> Tally {
    var s = old
    if length > 0 { s.prior = length }
    return s
}

fn route(old: Tally, symbol: usize) -> Tally {
    var t = old
    if symbol == 255 { return t }
    if symbol == 0 || symbol == 9 {
        t.thin = t.thin + 1
        return advance(t)
    }
    if symbol >= 12 && symbol <= 127 {
        t.band = t.band + 1
        return advance(t)
    }
    if symbol > 255 {
        t.large = t.large + 1
        return advance(t)
    }
    if symbol == 0 || symbol == 8 { t.eights = t.eights + 1 }
    if symbol >= 8 { t.other = t.other + 1 }
    return keep(clear(t), t.span)
}

fn walk(src: &Array<usize>) -> Tally {
    var acc = Tally { thin: 0, band: 0, large: 0, eights: 0, other: 0,
        span: 0, starts: 0, longest: 0, prior: 0 }
    var cursor: usize = 0
    while cursor < src.len {
        let v = src[cursor]
        acc = route(acc,v)
        cursor = cursor + 1
    }
    return acc
}
"""

DRIVER = """
#include <stdio.h>
int main(void) {
    size_t n, data[1024];
    while (fread(&n,8,1,stdin)==1) {
        if (n>1024 || fread(data,8,n,stdin)!=n) return 2;
        Array_0_usize src={.len=n,.data=data};
        S_Tally t=fn_walk(&src);
        size_t out[]={t.f_thin,t.f_band,t.f_large,t.f_eights,t.f_other,
                      t.f_span,t.f_starts,t.f_longest,t.f_prior};
        if (fwrite(out,8,9,stdout)!=9) return 3;
    }
    return ferror(stdin);
}
"""
MAX = 2**64-1


def oracle(words):
    # 255 is transparent. Split the remaining stream into maximal runs.
    thin = words.count(0)+words.count(9)
    band = sum(w in range(12,128) for w in words)
    large = sum(w>=256 for w in words)
    other = sum(w in (8,10,11) or 128<=w<255 for w in words)
    text = "".join("x" if w in (0,9) or 12<=w<=127 or w>=256 else " " for w in words if w!=255)
    parts = text.split(" ")
    runs = [len(p) for p in parts if p]
    prior = next((len(p) for p in reversed(parts[:-1]) if p),0)
    return struct.pack("<9Q",thin,band,large,words.count(8),other,len(parts[-1]),
                       len(runs),max(runs,default=0),prior)


def check(emit,modes=("expanded","inner","select")):
    if not __debug__ or sys.byteorder!="little":
        raise RuntimeError("requires assertions and little endian")
    def base(text):
        code,plan = combined.emit(text,"walk","fold")
        assert plan["walk"]["route"]["above"]==4
        return code
    units = {"fold":base(PROGRAM)}
    bad = [("span: 0","span: 1"), ("s.span + 1","s.span + 2"), ("s.span = 0","s.span = s.span - 1"),
           ("t.other + 1","t.other + 2"), ("keep(clear(t), t.span)","keep(t, t.span)"),
           ("keep(clear(t), t.span)","keep(clear(t), t.span + 1)")]
    for mode in modes:
        units[mode],plan = emit(PROGRAM,"walk",mode)
        assert plan and units[mode]!=units["fold"]
        for before,after in bad:
            assert PROGRAM.count(before)==1
            text = PROGRAM.replace(before,after)
            assert emit(text,"walk",mode)==(base(text),{}),(mode,before,after)
    cases = [(),tuple(range(1024)),(MAX,)*1023+(8,), (0,9,255,12,8,8,256,255)]
    cases.extend(product((0,8,9,10,127,128,255,256,MAX),repeat=3))
    for v in range(256):
        cases.extend(((v,),(v+256,),(MAX-255+v,),(0,v,255,256+v,MAX,8,1)))
    feed = b"".join(struct.pack("<"+"Q"*(1+len(words)),len(words),*words) for words in cases)
    reply = b"".join(map(oracle,cases))
    for (name,code),cc,san in product(units.items(),CC,(False,True)):
        with TemporaryDirectory() as work:
            wd = Path(work)
            (wd/"test.c").write_text(code+DRIVER)
            opts = flags(cc,san)
            run(wd,cc,"-std=c11",*opts,"-DNOVA_CAP=1024","-c","test.c","-o","test.o")
            if san:
                symbols = run(wd,"nm","-u","test.o")
                assert "__asan_report_" in symbols and "__ubsan_handle_" in symbols
            run(wd,cc,*opts,*(["-no-pie"] if san else []),"test.o","-o","test")
            p = sp.run([wd/"test"],input=feed,cwd=wd,capture_output=True,timeout=10,env=CHECK_ENV)
            assert (p.returncode,p.stdout,p.stderr)==(0,reply,b""),(name,cc,san,p.returncode,p.stderr[:200])
    return dict(cases=len(cases),builds=len(units)*4,refusals=len(bad)*len(modes),
                feed=digest(feed),reply=digest(reply))


if __name__=="__main__":
    import json
    from guarded import emit
    print(json.dumps(check(emit),sort_keys=True,indent=1))
