"""Static experiment. Duplicate only the already checked private definitions of the cold arm."""
from argparse import ArgumentParser
from functools import lru_cache
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest.mock import patch

import isolate
from inspect_plain import collect
from plain import HERE, NAME, augmented, edges, emit, p, refs
from stride import passing

FALLBACK = isolate.isolate
LABEL = "carry_fast"
PRIVATE = re.compile(r"\b(slot_[A-Za-z0-9_]+)\(")


def duplicate(text,owner,*,budget=32768,words=2048):
    c = passing.Compiler(text,opt_ranges=True)
    stock = c.build(library=True)
    single,plan = passing.choose(c,stock,owner,budget=budget//2,snapshot_words=words//2)
    if not plan:
        return None
    (step,meta), = plan[owner].items()
    prefix = stock.removesuffix("".join(c.done.values()))
    assert single.startswith(prefix) and "cold_slot_" not in single
    private = "".join(single[len(prefix):].splitlines(True)[:meta["lines"]])
    assert meta["copies"]==0 and 2*meta["fields"]<=words
    assert private.endswith("}\n") and 2*private.count("\n")<=budget
    names = re.findall(r"^static \w+ (slot_\w+)\(",private,re.M)
    assert len(set(names))==len(names)==meta["definitions"]
    assert set(PRIVATE.findall(private))==set(names)
    assert set(re.findall(r"\bslot_\w+",private))==set(names)
    assert '"' not in "\n".join(line for line in private.splitlines() if "slot_" in line)
    guarded,proof = emit(text,owner,"carry")
    assert proof and guarded.startswith(prefix+private) and "cold_slot_" not in guarded
    original = FALLBACK(guarded,owner)
    start = original.index(isolate.ATTRIBUTE)
    end = original.index("\n}\n",start)+3
    slow = original[start:end]
    assert PRIVATE.findall(slow)==["slot_"+step]
    assert PRIVATE.findall(original[end:])==["slot_"+step]
    def rename(body):
        return PRIVATE.sub(r"cold_\1(",body)
    copy = rename(private)
    changed = rename(slow)
    assert copy.replace("cold_slot_","slot_")==private
    assert changed.replace("cold_slot_","slot_")==slow
    new = original[:start]+copy+changed+original[end:]
    assert new.count(isolate.ATTRIBUTE)==1 and new.endswith(original[end:])
    assert new.replace(copy,"",1).replace(changed,slow,1)==original
    return guarded,new,meta


@lru_cache(maxsize=1)
def variants():
    entries = {}
    files = p.speed.inputs()
    for b in range(6):
        raw,new,meta = duplicate(p.speed.module("batch",files[b]),"batch")
        wrapper = "\n"+p.speed.wrapper("batch",True)
        entries["batch",raw+wrapper] = new+wrapper,meta
    for layout in edges.LAYOUTS:
        raw,new,meta = duplicate(edges.program(*layout),"scan")
        entries["scan",raw] = new,meta
    assert len(entries)==9
    return entries


def apply(raw,owner):
    return variants()[owner,raw][0]


def objects(folder):
    data = augmented()
    with patch.object(isolate,"isolate",apply), isolate.install(LABEL,data) as selected:
        db = refs(folder/LABEL/"checks",selected)
    assert (folder/LABEL/"clients.txt").read_bytes()==(HERE/"plain-clients.txt").read_bytes()
    with TemporaryDirectory() as work:
        for cc in p.CC:
            for b in range(6):
                row = collect(Path(work),selected,db,cc,b,NAME,detail=True)
                slow, = row["separate_slow"]
                assert any(dst==slow[0] for _,_,dst in row["edges"])
                row["name"] = "private"
                row["single"] = variants()["batch",data[b,LABEL]][1]
                row["stock"] = db["batch",cc,b,"stock"]["text"]
                yield row


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("--check",type=Path,metavar="VECTORS")
    opt = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if opt.check:
        with patch.object(isolate,"isolate",apply):
            isolate.inputs(LABEL,opt.check,opt.folder/LABEL)
    else:
        for row in objects(opt.folder):
            print(json.dumps(row,sort_keys=True),flush=True)
