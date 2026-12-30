"""Exhaustive low bytes, aliased high words and forced first arithmetic stops."""
from itertools import product
import json
from pathlib import Path
import signal
import struct
import subprocess as sp
from tempfile import TemporaryDirectory

from controls import old, EXTRA, CC, sources
from model import digest, frame

MAX = 2**64-1
CANDIDATES = ("carry","carry_root",*EXTRA)
HALT = (
    (49, ("bytes","line_len","digits"), "64:15"),
    (10, ("lines","empty_lines"), "56:15"),
    (10, ("empty_lines",), "58:37"),
    (65, ("line_len","upper","words"), "68:18"),
    (97, ("lower","words"), "71:19"),
    (90, ("upper","word_len"), "75:19"),
    (48, ("digits","word_len"), "79:20"),
    (95, ("underscores","words"), "83:25"),
    (57, ("words",), "30:36"),
    (95, ("word_len",), "31:18"),
    (9, ("blanks",), "86:45"),
    (MAX, ("high",), "87:31"),
    (266, ("line_len","lines"), "68:18"),
    (321, ("high","upper"), "87:31"),
    (351, ("high","underscores"), "87:31"),
    (288, ("high","blanks"), "87:31"),
)


def words():
    # An out-of-byte-domain word is high, a separator and never LF.
    for low in range(256):
        yield (97,low,65,low+256,48,MAX-255+low,95,10)
    yield tuple(range(512))
    yield tuple(reversed(range(512)))
    for triple in product((10,65,32,256,266,321,351,288,MAX),repeat=3):
        yield triple


def inputs():
    feed,reply = bytearray(),bytearray()
    for seq in words():
        equivalent = bytes(x if x < 256 else 128 for x in seq)
        feed += struct.pack("<"+"Q"*(1+len(seq)),len(seq),*seq)
        reply += struct.pack("<Q",1)+frame(equivalent)[1]
    return bytes(feed),bytes(reply)


def driver():
    out = ["#include <stdio.h>", "int main(void) { unsigned i;",
           'if (scanf("%u", &i)!=1) return 2;', "switch(i) {"]
    for i,(word,fields,_) in enumerate(HALT):
        init = ",".join(f".f_{k}=SIZE_MAX" for k in fields)
        out.append(f"case {i}: {{ S_Stats v = {{{init}}}; slot_step(&v,UINT64_C({word})); break; }}")
    return "\n".join(out+["default: return 3;", "} return 4; }",""])


def validate():
    raw = sources()[0]
    feed,reply = inputs()
    count = sum(1 for _ in words())
    assert count==987 and len(HALT)==16
    for cc,name,san in product(CC,CANDIDATES,(False,True)):
        with TemporaryDirectory() as work:
            wd = Path(work)
            old.build(wd,cc,"carry",raw[name],san=san,verify=True)
            def run(exe,data):
                return sp.run([wd/exe],input=data,cwd=wd,capture_output=True,timeout=10,
                              env=old.CHECK_ENV)
            p = run("exec",feed)
            assert not p.returncode and not p.stderr and p.stdout==reply,(name,p.stderr[:500])
            text = raw[name]+driver()
            (wd/"step.c").write_text(text)
            old.run(wd,cc,"-std=c11",*old.flags(cc,san),*(["-no-pie"] if san else []),
                    "-DNOVA_CAP=524288","step.c","-o","step")
            stops = []
            for i,(_,_,site) in enumerate(HALT):
                p = run("step",f"{i}\n".encode())
                assert p.returncode==-signal.SIGABRT and not p.stdout
                assert p.stderr==f"{site}: Nova trap: overflow\n".encode(),(name,i,p.stderr[:500])
                stops.append(p.stderr)
            row = dict(cc=cc,name=name,san=san,source=digest(text.encode()),cases=count,
                       feed=digest(feed),reply=digest(reply),traps=len(stops),errors=digest(b"".join(stops)))
            print(json.dumps(row,sort_keys=True),flush=True)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    validate()
