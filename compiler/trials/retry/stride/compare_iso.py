"""Cross-check object identifiers and apply the static comparison fixed before the probe."""
from argparse import ArgumentParser
from itertools import product
import json
from pathlib import Path
import re

from isolate import ARMS, install
from plain import HERE, NAME, augmented, p, refs


def shape(row):
    # Compare ordered destinations, not displacement or printed address.
    return (row["entry"],row["mnemonics"],[(op,dst) for _,op,dst in row["edges"] if dst!="*"])


def load(root):
    data = augmented()
    original = refs(HERE/"plain-checks",data)
    known = {}
    for name in ARMS:
        assert (root/name/"clients.txt").read_bytes()==(HERE/"plain-clients.txt").read_bytes()
        with install(name,data) as selected:
            known[name] = refs(root/name/"checks",selected)
    cases = list(product(p.CC,range(6),ARMS))
    for file in (HERE/"objects.jsonl",root/"objects.jsonl"):
        for (cc,b,name),line in zip(cases,file.read_text().splitlines(),strict=True):
            row = json.loads(line)
            assert (cc,b,name)==(row["cc"],row["block"],row["name"])
            assert any(dst=="fn_batch" for _,_,dst in row["adapter"])
            if file.parent==HERE:
                assert row["object"]==original["batch",cc,b,name]["object"]
                assert not row["separate_slow"]
                continue
            record = known[name]["batch",cc,b,NAME]
            assert row["object"]==record["object"] and row["text"]==record["text"]
            assert row["entry"] and re.fullmatch("[0-9a-f]{64}",row["mnemonics"])
            slow, = row["separate_slow"]
            assert slow[0].startswith("stride_slow_batch") and slow[1]>0
            assert any(dst==slow[0] for _,_,dst in row["edges"])
            assert 0<row["instructions"]<=row["owner_bytes"]<row["text"]
            yield row


def compare(rows):
    assert [(r["cc"],r["block"],r["name"]) for r in rows]==list(product(p.CC,range(6),ARMS))
    matches = 0
    for a,b in zip(rows[::2],rows[1::2],strict=True):
        same = [x==y for x,y in zip(shape(a),shape(b),strict=True)]
        matches += all(same)
        yield dict(cc=a["cc"],block=a["block"],entry=same[0],ops=same[1],targets=same[2],
                   fast=[a["owner_bytes"],b["owner_bytes"]],
                   slow=[a["separate_slow"][0][1],b["separate_slow"][0][1]],
                   text=[a["text"],b["text"]])
    yield dict(matches=matches,total=len(rows)//2)


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("folder",type=Path)
    opt = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    for record in compare(list(load(opt.folder))):
        print(json.dumps(record,sort_keys=True))
