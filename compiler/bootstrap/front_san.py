"""Instrument the checker, series checker and emitter of the private stage."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import array_san
from dual_order import checks, digest, dumps
from front_audit import SAVED, TAGS, invocation, row_bytes, samples
from front_edge import data
from front_stage import stage
from loan_kits import manifest


def run(kits, tag, split, installed=False):
    os.environ.update(ASAN_OPTIONS="detect_leaks=1:halt_on_error=1",
                      UBSAN_OPTIONS="halt_on_error=1")
    rows = samples()
    control = kits/tag
    previous = json.loads((SAVED/"stock.json").read_text())["records"]
    ref = json.loads((SAVED/"prefix.json").read_text())
    assert manifest(control)=={k:v for k,v in ref["tools"][tag].items() if k!="trace"}
    with TemporaryDirectory() as work:
        root = Path(work)
        kit = root/"instrumented"
        source = array_san.HERE if installed else stage(root/"private")
        with patch.object(array_san, "HERE", source):
            array_san.compile_kit(kit,control,tag,split)
        array_san.exercise(kit)
        lines = checks(kit,rows,root)
        n = 0
        for (_,_,raw,_),line,old,entry in zip(rows,lines,previous,ref["records"],strict=True):
            assert digest(raw)==entry[2] and line==row_bytes(entry)
            if line == b"0\n":
                assert invocation(kit/"check",raw) == (0,b"",b"")
                status,out,err = invocation(kit/"emit",raw)
                assert status==0 and not err and [len(out),digest(out)]==entry[4]
                n+=1
            elif line != row_bytes(old):
                for tool in ("check","emit"):
                    assert invocation(kit/tool,raw)==(2,b"",line)
                n+=1
        edges = [("edge",*r) for r in data()]
        observed = checks(kit,edges,root)
        for (_,label,raw,_),line,record in zip(edges,observed,json.loads((SAVED/"edge.json").read_text()),strict=True):
            assert [label,digest(raw)]==record[:2] and line==(dumps(record[3])+"\n").encode()
        print(tag,"split",int(split),"tools",3,"series",len(lines),"single",n,"edges",len(edges))


if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("kits",type=Path)
    p.add_argument("--installed",action="store_true")
    opt=p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    for tag in TAGS:
        run(opt.kits.resolve(),tag,tag in ("counter-gcc","owner-clang"),opt.installed)
