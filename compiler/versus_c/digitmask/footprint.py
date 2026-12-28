"""Count static gather and permutation instructions. Match whole objects to both runs."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

import timing
from timing import candidate, rt
from cases import digest, save, stamp

ARCHIVE = candidate.ROOT / "instructions.json"
DUMP = ["objdump","-d","--no-show-raw-insn","-Mintel","work.o"]


def counts(text):
    active = None
    symbols = {}
    for line in text.splitlines():
        header = re.fullmatch(r"[a-f0-9]+ <(.+)>:",line)
        if header:
            active = header[1]
            assert active not in symbols
            symbols[active] = Counter()
        match = re.match(r"^\s*[a-f0-9]+:\s+([a-z][a-z0-9]*)\b",line)
        if match:
            assert active is not None
            symbols[active][match[1]]+=1
    assert "solve" in symbols and all(symbols.values())
    return symbols


def collect():
    version = sp.check_output(["objdump","--version"],text=True).splitlines()[0]
    rows = []
    with TemporaryDirectory() as work:
        root = Path(work)
        for cc in rt.CC:
            for (task,mode),source in timing.sources().items():
                code,trace = timing.generate(source,mode)
                unit = code if mode=="c" else code+rt.native.bridge(task)
                (root/"work.c").write_text(unit)
                sp.run([cc,*rt.FLAGS,"-c","work.c","-o","work.o"],cwd=root,check=True)
                asm = sp.check_output(DUMP,cwd=root,text=True,env=dict(os.environ,LC_ALL="C"))
                rows.append(dict(cc=cc,task=task,mode=mode,unit=digest(unit),dump=digest(asm),
                                 object_hash=digest((root/"work.o").read_bytes()),
                                 symbols=counts(asm)))
    return dict(objdump=version,command=DUMP,rows=rows,checksum=stamp(rows))


def check(data,runs):
    assert data["command"]==DUMP and data["objdump"] and stamp(data["rows"])==data["checksum"]
    expected = {(cc,t,m) for cc in rt.CC for t,m in timing.sources()}
    assert len(data["rows"]) == len(expected)
    print("cc task mode object_text all gather vperm")
    for row in data["rows"]:
        key = tuple(row[k] for k in ("cc","task","mode"))
        expected.remove(key)
        for _,builds,_ in runs:
            build = builds[key]
            for field in ("object_hash","unit"):
                assert build[field]==row[field],(key,field)
        assert len(bytes.fromhex(row["dump"]))==32 and "solve" in row["symbols"]
        ops = Counter()
        for block in row["symbols"].values():
            assert block and all(n>0 for n in block.values())
            ops.update(block)
        gather = sum(n for k,n in ops.items() if k.startswith(("vpgather","vgather")))
        perm = sum(n for k,n in ops.items() if k.startswith("vperm"))
        print(*key,build["object_text"],sum(ops.values()),gather,perm)
    assert not expected


def thresholds(runs):
    assert len(runs)==2
    for cc in rt.CC:
        for task in rt.TASKS:
            limit = .9 if (cc,task)==("clang","T") else 1.05
            chosen = []
            prices,peaks,controls = [],[],[]
            for _,_,stats in runs:
                for order in rt.native.ORDERS:
                    for m,ref in timing.PAIRS:
                        ratio,peak,_ = stats[cc,task,order,m,ref]
                        if m==ref:
                            controls.append(ratio)
                        else:
                            (prices if ref=="c" else chosen).append(ratio)
                            peaks.append(peak)
            assert len(controls)==len(peaks)==8 and len(chosen)==len(prices)==4
            print(cc,task,"threshold",max(chosen)<=limit,"C",max(prices)<=1.10,
                  "memory",max(peaks)<=32768,"controls",min(controls),max(controls),
                  all(.95<=r<=1.05 for r in controls))


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("--new",type=Path)
    p.add_argument("--archive",type=Path,default=ARCHIVE)
    p.add_argument("--first",type=Path,default=candidate.ROOT/"first")
    p.add_argument("--repeat",type=Path,default=candidate.ROOT/"repeat")
    args = p.parse_args()
    if not __debug__ or args.new and args.new.exists():
        p.error("keep assertions, use a fresh path")
    data = collect() if args.new else json.loads(args.archive.read_text())
    with timing.experiment():
        results = [rt.replay(folder,seed)
                   for folder,seed in zip((args.first,args.repeat),timing.SEEDS,strict=True)]
    check(data,results)
    thresholds(results)
    if args.new:
        save(args.new,data)
