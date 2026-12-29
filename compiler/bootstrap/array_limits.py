"""Check receiver methods at profile, input and emission limits. No generated program is run."""
from argparse import ArgumentParser
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

SIZE = b'{"code":"B4_INPUT","reason":"size","pos":null,"span":null}\n'
BODY = b'{"code":"B4_PROFILE","reason":"body","pos":"1:4","span":[3,4]}\n'
FULL = b'{"code":"B4_EMIT","reason":"generation","pos":null,"span":null}\n'
ARGS = b'{"code":"B4_INPUT","reason":"arguments","pos":null,"span":null}\n'
MAX = 4194560


def invoke(cmd, src, error=b""):
    p = sp.run(cmd,input=src,capture_output=True,timeout=60)
    assert (p.returncode,p.stderr)==(2 if error else 0,error), (cmd,p.returncode,p.stderr[:250])
    assert not error or not p.stdout, (cmd,len(p.stdout))
    return p.stdout


def exercise(kit, dense=True):
    emit=[kit/"emit","--diagnostics=json"]
    wrap=["bash",kit/"c11.sh","--diagnostics=json"]
    prefix=(kit/"prefix.h").read_bytes()
    rows=[]
    for op in ("remove","truncate"):
        def program(arg,reps=1):
            return ("fn f(a:&mut Array<usize>){"+f"a.{op}({arg})\n"*reps+"}").encode()
        raw=program("0")
        for size in (131071,131072,131073):
            rows.append((raw.ljust(size), SIZE if size>131072 else b""))
        for last,reps,err in (("a.len",127,b""),("1",128,BODY)):
            rows.append((program("0+"*reps+last),err))
        if dense:
            rows.append((program("0",8000),b""))
        for src in (raw,rows[-1][0]) if dense else (raw,):
            body=invoke(emit,src)
            assert body and len(body)<=32*len(src)+256
            print(op,"bytes",len(src),"body",len(body),"default",32*len(src)+256)
            for cap,err in ((0,FULL),(len(body)-1,FULL),(len(body),b""),(MAX,b""),(MAX+1,ARGS)):
                assert invoke([*emit,str(cap)],src,err)==(b"" if err else body)
                assert invoke([*wrap,f"--capacity={cap}"],src,err)==(b"" if err else prefix+body)
    with TemporaryDirectory() as tmp:
        paths=[]
        for i,(src,err) in enumerate(rows):
            assert not invoke([kit/"check"],src,err)
            body=invoke(emit,src,err)
            assert bool(body)!=bool(err)
            assert invoke(wrap,src,err)==(b"" if err else prefix+body)
            path=Path(tmp)/str(i)
            path.write_bytes(src)
            paths.append(path)
        assert invoke([kit/"check-series",*paths],b"")==b"".join(err or b"0\n" for _,err in rows)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("kit",type=Path)
    a=p.parse_args()
    if not __debug__:
        p.error("use Python without -O")
    exercise(a.kit.resolve())
