"""Static and dynamic diagnostics of Flights after the failed calibration."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
import signal
import subprocess as sp
from tempfile import TemporaryDirectory

from bench import CC, HERE, NOVA, CHECK_ENV, compile_c, emit, verify
from oracle import START, FLIGHT, digest


def inline(code):
    # This is an experiment on three trusted libraries, not an arbitrary C parser.
    start = "void fn_report("
    assert code.count(start) == 1 and "always_inline" not in code
    # Retain external linkage and the original definition for other callers.
    return code.replace(start, "__attribute__((always_inline)) " + start)


def counterexamples():
    for name,h,m,idx in (
            ("clock",2**64-1,0,None), ("small",19,499,24), ("medium",19,500,48),
            ("large",19,1000,72), ("amount",19,20000,0)):
        values = [0]*96
        if idx is not None:
            values[idx] = 2**64-1
        yield name, START.pack(1,*values) + FLIGHT.pack(h,m)


def disassemble(exe):
    text = sp.check_output(["objdump","-d","--no-show-raw-insn",exe], text=True)
    symbols = dict(re.findall(r"^[0-9a-f]+ <([^>]+)>:\n((?: +[0-9a-f]+:.*\n)+)",text,re.M))
    assert "fn_report" in symbols
    main = symbols["aggregate"]
    enters = "<fn_report>" in main
    path = main + (symbols["fn_report"] if enters else "")
    branches = re.findall(r"^\s+[0-9a-f]+:\s+j(?!mp)[a-z]+\s",path,re.M)
    return dict(call=enters, branches=len(branches), cmov=path.count("cmov"),
                conditional_adds=len(re.findall(r"\bj[bo]\s",path)))


def prepare(out):
    out.mkdir()
    history = {}
    counts = {}
    for stem in (*NOVA,"flags"):
        code = emit((HERE / (stem+".nova")).read_text())
        for name,c in ((stem,code),(stem+"_in",inline(code))):
            (out/(name+".c")).write_text(c)
            for cc in CC:
                for san in (False,True):
                    with TemporaryDirectory() as work:
                        exe,_ = compile_c(Path(work),name,cc,c,san=san,check=True)
                        r = verify(exe,5)
                        assert r["ok"] and r["cases"] == 338
                        for case,raw in counterexamples():
                            p = sp.run([exe], input=raw, capture_output=True, env=CHECK_ENV, timeout=30)
                            assert p.returncode == -signal.SIGABRT and not p.stdout
                            msg = p.stderr.decode()
                            assert re.fullmatch(r"\d+:\d+: Nova trap: overflow\n",msg)
                            assert history.setdefault(stem,{}).setdefault(case,msg) == msg
                with TemporaryDirectory() as work:
                    exe,_ = compile_c(Path(work),name,cc,c)
                    row = disassemble(exe)
                    if name.endswith("_in"):
                        assert not row["call"]
                    counts[name+"-"+cc] = dict(row, source=digest(c.encode()), elf=digest(exe.read_bytes()))
    print(json.dumps(dict(programs=counts,traps=history),indent=1,sort_keys=True))


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("out",type=Path)
    opt = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    prepare(opt.out)
