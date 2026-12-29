"""Replay both comparisons with the same canonicalization of merged private aliases."""
from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path
import re
from unittest.mock import patch

from compare_iso import load
from private import HERE, LABEL, NAME, apply, augmented, isolate, p, refs, variants


def destination(target):
    labels = sorted({s.removeprefix("cold_") if s.startswith("cold_slot_") else s
                     for s in target.split("|")})
    return "|".join(labels)


def shape(row):
    return [row["entry"],row["mnemonics"],[(op,destination(dst)) for _,op,dst in row["edges"]
                                          if dst!="*"]]


def compare(folder):
    assert (folder/LABEL/"clients.txt").read_bytes()==(HERE/"plain-clients.txt").read_bytes()
    old = {(r["cc"],r["block"],r["name"]):r for r in load(HERE/"isolated")}
    data = augmented()
    with patch.object(isolate,"isolate",apply), isolate.install(LABEL,data) as selected:
        db = refs(folder/LABEL/"checks",selected)
    counts, peak = [0,0], 0.
    lines = (folder/"objects.jsonl").read_text().splitlines()
    for (cc,b),line in zip(product(p.CC,range(6)),lines,strict=True):
        row = json.loads(line)
        assert (cc,b,"private")==tuple(row[k] for k in ("cc","block","name"))
        assert row["single"]==variants()["batch",data[b,LABEL]][1]
        assert row["stock"]==db["batch",cc,b,"stock"]["text"]
        ref = db["batch",cc,b,NAME]
        assert row["object"]==ref["object"] and row["text"]==ref["text"]
        assert row["entry"] and re.fullmatch("[0-9a-f]{64}",row["mnemonics"])
        slow, = row["separate_slow"]
        assert slow[0].startswith("stride_slow_batch") and slow[1]>0
        assert any(dst==slow[0] for _,_,dst in row["edges"])
        assert all(not dst.startswith("?") for _,_,dst in row["edges"])
        results = []
        for i,name in enumerate((LABEL,NAME)):
            a = old[cc,b,name]
            same = [x==y for x,y in zip(shape(row),shape(a),strict=True)]
            results.append(same)
            counts[i] += all(same)
        ratio = row["text"]/row["stock"]
        peak = max(peak,ratio)
        yield dict(cc=cc,block=b,shared=results[0],plain=results[1],
                   owner=row["owner_bytes"],slow=slow[1],size=ratio)
    yield dict(shared=counts[0],plain=counts[1],worst=peak,proceed=counts[1]==12 and peak<=1.5)


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("folder",type=Path)
    opt = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    for record in compare(opt.folder):
        print(json.dumps(record,sort_keys=True))
