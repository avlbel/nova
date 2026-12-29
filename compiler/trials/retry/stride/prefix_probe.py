"""Static comparison on the original six edits. No timing and no changes to the old controls."""
from argparse import ArgumentParser
from collections import Counter
from itertools import product
import json
import os
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch

from inspect_plain import collect, tr
from compare_private import destination
from prefix import apply, isolate, p
from plain import HERE, NAME, augmented, refs

LABEL = "carry_fast"
GROUPS = ("shared","plain","full","prefix")


def experiment(root):
    data = augmented()
    original = {}
    for folder,label in [(HERE/"isolated","shared"),(HERE/"isolated","plain"),
                         (HERE/"separated","full"),(root,"prefix")]:
        n = NAME if label=="plain" else LABEL
        assert (folder/n/"clients.txt").read_bytes()==(HERE/"plain-clients.txt").read_bytes()
        if label=="full":
            from private import apply as change
        elif label=="prefix":
            change = apply
        else:
            change = isolate.isolate
        with patch.object(isolate,"isolate",change), isolate.install(n,data) as selected:
            db = refs(folder/n/"checks",selected)
        original[label] = selected,db
    return original


def cold(root,row):
    def read(*args):
        return sp.check_output(["objdump",*args,root/"solution.o"],text=True,
                               env=dict(os.environ,LC_ALL="C"))
    sizes, labels, names = tr.sections(read("-t"))
    groups = tr.instructions(read("-drw","--no-show-raw-insn"),sizes)
    (label,size), = row["separate_slow"]
    k = names[label]
    assert sizes[k]==size
    entry,edges,ops = [],[],[]
    before = True
    for offset,op,args in groups[k]:
        ops.append(op)
        if op.startswith("j") or op in tr.CALL or op.startswith("ret"):
            before = False
        if before:
            entry.append(op+" "+args.strip())
        if op in tr.CALL | tr.JUMP:
            dst = tr.target(op,args,k,sizes,labels,names)
            if dst:
                edges.append((offset,op,dst))
    return dict(entry=entry,edges=edges,instructions=len(ops),owner_bytes=size,
                mnemonics=p.speed.digest(" ".join(ops).encode()))


def schedule():
    return product(p.CC,range(6),GROUPS)


def scan(root):
    sources = experiment(root)
    with TemporaryDirectory() as work:
        for cc,b,label in schedule():
            text,db = sources[label]
            row = collect(Path(work),text,db,cc,b,NAME,detail=True)
            row["name"] = label
            row["cold"] = cold(Path(work),row)
            row["stock"] = db["batch",cc,b,"stock"]["text"]
            yield row


def paired(target):
    labels = set(target.split("|"))
    return "|".join(sorted(s for s in labels
                           if not (s.startswith("cold_slot_") and s[5:] in labels)))


def parts(row,normalize):
    return [row["entry"],row["mnemonics"],[(op,normalize(dst))
                                         for _,op,dst in row["edges"] if dst!="*"]]


def same(a,b,normalize=destination):
    return [x==y for x,y in zip(parts(a,normalize),parts(b,normalize),strict=True)]


def validate(row,ref):
    assert row["object"]==ref["object"] and row["text"]==ref["text"]
    assert any(dst=="fn_batch" for _,_,dst in row["adapter"])
    (name,size), = row["separate_slow"]
    assert name.startswith("stride_slow_batch") and size==row["cold"]["owner_bytes"]
    assert any(dst==name for _,_,dst in row["edges"])
    assert row["calls"]==dict(Counter(dst for _,op,dst in row["edges"] if op in tr.CALL))
    for body in (row,row["cold"]):
        assert body["entry"] and re.fullmatch("[0-9a-f]{64}",body["mnemonics"])
        assert 0<body["instructions"]<=body["owner_bytes"]<row["text"]
        offsets = []
        for off,op,dst in body["edges"]:
            assert op in tr.CALL | tr.JUMP and 0<=off<body["owner_bytes"]
            assert dst and not dst.startswith("?")
            offsets.append(off)
        assert offsets==sorted(set(offsets))


def read(root):
    controls = {}
    for folder in ("isolated","separated"):
        for line in (HERE/folder/"objects.jsonl").read_text().splitlines():
            item = json.loads(line)
            label = {LABEL:"shared",NAME:"plain","private":"full"}[item["name"]]
            key = item["cc"],item["block"],label
            assert key not in controls
            controls[key] = dict(item,name=label)
    assert len(controls)==36
    sources = experiment(root)
    rows = {}
    for k,line in zip(schedule(),(root/"objects.jsonl").read_text().splitlines(),strict=True):
        cc,b,label = k
        row = rows[k] = json.loads(line)
        assert (row["cc"],row["block"],row["name"])==k
        _,db = sources[label]
        validate(row,db["batch",cc,b,NAME])
        assert row["stock"]==db["batch",cc,b,"stock"]["text"]
        if label!="prefix":
            expected = controls[k]
            assert all(row[field]==value for field,value in expected.items() if field!="single")
    return rows


def summary(rows):
    assert set(rows)==set(schedule())
    counts = Counter()
    ratios = []
    for cc,b in product(p.CC,range(6)):
        row = rows[cc,b,"prefix"]
        ratio = row["text"]/row["stock"]
        ratios.append(ratio)
        out = dict(cc=cc,block=b,size=ratio,hot=row["owner_bytes"],slow=row["cold"]["owner_bytes"])
        for label in GROUPS[:-1]:
            other = rows[cc,b,label]
            out[label] = same(row,other)
            out[label+"_cold"] = same(row["cold"],other["cold"])
            counts[label] += all(out[label])
        out["strict"] = same(row,rows[cc,b,"plain"],paired)
        counts["strict"] += all(out["strict"])
        yield out
    yield dict(matches=dict(counts),worst=max(ratios),
               proceed=counts["plain"]==counts["strict"]==12 and max(ratios)<=1.50)


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("folder",type=Path)
    opt = parser.add_mutually_exclusive_group()
    opt.add_argument("--check",type=Path,metavar="VECTORS")
    opt.add_argument("--objects",action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.check:
        with patch.object(isolate,"isolate",apply):
            isolate.inputs(LABEL,args.check,args.folder/LABEL)
    else:
        for record in (scan(args.folder) if args.objects else summary(read(args.folder))):
            print(json.dumps(record,sort_keys=True),flush=True)
