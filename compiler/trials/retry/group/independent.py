"""Independent three-way dispatch. The final category is all words above 255."""
from itertools import product
from pathlib import Path
import signal
import struct
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent/d) for d in ("counts","profile")]
import transition
from prepare import CC, CHECK_ENV, flags, run
from model import digest

PROGRAM = """struct Tally {
    thin: usize
    band: usize
    large: usize
    missed: usize
    visits: usize
    stamp: usize
}

fn observe(old: Tally) -> Tally {
    var y = old
    y.visits = y.visits + 1
    y.stamp = y.thin + 3 * y.band + 7 * y.large
    if y.large == 2 { y.stamp = y.thin - 1 }
    return y
}

fn classify(old: Tally, symbol: usize) -> Tally {
    var t = old
    if symbol == 255 { return t }
    if symbol == 0 || symbol == 9 {
        t.thin = t.thin + 1
        return observe(t)
    }
    if symbol >= 12 && symbol <= 127 {
        t.band = t.band + 1
        return observe(t)
    }
    if symbol > 255 {
        t.large = t.large + 1
        return observe(t)
    }
    t.missed = t.missed + 1
    return t
}

fn walk(src: &Array<usize>) -> Tally {
    var acc = Tally { thin: 0, band: 0, large: 0, missed: 0, visits: 0, stamp: 0 }
    var cursor: usize = 0
    while cursor < src.len {
        let v = src[cursor]
        acc = classify(acc,v)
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
        size_t out[]={t.f_thin,t.f_band,t.f_large,t.f_missed,t.f_visits,t.f_stamp};
        if (fwrite(out,8,6,stdout)!=6) return 3;
    }
    return ferror(stdin);
}
"""
MAX = 2**64-1
MODES = ("table","fold","compute")


def pack(words):
    return struct.pack("<"+"Q"*(1+len(words)),len(words),*words)


def oracle(words):
    thin = words.count(0)+words.count(9)
    band = sum(w in range(12,128) for w in words)
    large = sum(w>=256 for w in words)
    visits = thin+band+large
    missed = len(words)-visits-words.count(255)
    assert large<2 or words[0]==0
    stamp = thin-1 if large==2 else thin+3*band+7*large
    return struct.pack("<6Q",thin,band,large,missed,visits,stamp)


def check(emit):
    if not __debug__ or sys.byteorder!="little":
        raise RuntimeError("requires assertions and little endian")
    def base(text):
        return transition.emit(text,"walk",levels=1)[0]
    units = {"count_root":base(PROGRAM)}
    bad = [("symbol > 255","symbol > 125"), ("symbol > 255","symbol > 256"),
           ("symbol == 9","t.missed == 9"), ("symbol == 9","symbol % 10 == 9"),
           ("thin: 0","thin: 1"), ("t.large + 1","t.large + 2"),
           ("t.large + 1\n        return observe(t)","t.large + 1\n        return t")]
    for mode in MODES:
        units[mode],plan = emit(PROGRAM,"walk",mode)
        assert plan and units[mode]!=units["count_root"]
        for before,after in bad:
            assert PROGRAM.count(before)==1
            text = PROGRAM.replace(before,after)
            assert emit(text,"walk",mode)==(base(text),{}),(mode,before,after)
    cases = [(),tuple(range(256)),tuple(reversed(range(256)))]
    for v in range(256):
        cases.extend(((v,),(v+256,),(MAX-255+v,),(0,v,256+v,MAX,255)))
    feed = b"".join(map(pack,cases))
    reply = b"".join(map(oracle,cases))
    traps = [(256,MAX),(255,257,127,11,266)]
    error = b"14:33: Nova trap: overflow\n"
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
            for data,wanted in [(feed,(0,reply,b"")),*[(pack(t),(-signal.SIGABRT,b"",error)) for t in traps]]:
                p = sp.run([wd/"test"],input=data,cwd=wd,capture_output=True,timeout=10,env=CHECK_ENV)
                assert (p.returncode,p.stdout,p.stderr)==wanted,(name,cc,san,p.returncode,p.stderr[:200])
    return dict(cases=len(cases),traps=len(traps),builds=len(units)*4,refusals=len(bad)*3,
                feed=digest(feed),reply=digest(reply),error=digest(error))


if __name__=="__main__":
    import json
    from combined import emit
    print(json.dumps(check(emit),sort_keys=True,indent=1))
