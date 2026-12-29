"""Static control for the interaction between slow and fast bodies, without timings."""
from argparse import ArgumentParser
from contextlib import contextmanager, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import plain
from plain import HERE, NAME, p, edges, emit
from inspect_plain import collect

ARMS = "carry_fast",NAME
ATTRIBUTE = "__attribute__((noinline))\n"


def isolate(raw, owner):
    head = "static S_" + ("R" if owner=="scan" else "Wallet") + " stride_slow_" + owner + "("
    assert raw.count(head)==1 and ATTRIBUTE+head not in raw
    isolated = raw.replace(head,ATTRIBUTE+head)
    assert isolated.count(ATTRIBUTE+head)==1
    return isolated


@contextmanager
def install(name, data):
    # Reuse the full checker under its original label, separately for each form.
    selected = dict(data)
    for b in range(6):
        selected[b,NAME] = isolate(data[b,name],"batch")
    original = plain.source

    def source(task, files, block, variant):
        if variant==NAME:
            return selected[block,NAME],{}
        return original(task,files,block,variant)

    def scan(text, owner, mode, guard, *, plain):
        raw,plan = emit(text,owner,mode,guard,plain=name==NAME)
        return (isolate(raw,"scan"),plan) if guard else (raw,plan)

    with patch.multiple(plain,augmented=lambda:selected,source=source,emit=scan):
        yield selected


def inputs(name, vectors, root):
    root.mkdir()
    with install(name,plain.augmented()) as selected:
        out = StringIO()
        with redirect_stdout(out):
            plain.clients()
        assert out.getvalue()==(HERE/"plain-clients.txt").read_text()
        (root/"clients.txt").write_text(out.getvalue())
        plain.check(vectors,root/"checks")
        plain.refs(root/"checks",selected)


def scan(root):
    data = plain.augmented()
    original = plain.refs(HERE/"plain-checks",data)
    known = {}
    for name in ARMS:
        assert (root/name/"clients.txt").read_bytes()==(HERE/"plain-clients.txt").read_bytes()
        with install(name,data) as selected:
            known[name] = selected,plain.refs(root/name/"checks",selected)

    before, after = [], []
    with TemporaryDirectory() as work:
        for cc in p.CC:
            for b in range(6):
                for name in ARMS:
                    first = collect(Path(work),data,original,cc,b,name)
                    before.append(json.dumps(first,sort_keys=True))
                    raw,db = known[name]
                    row = collect(Path(work),raw,db,cc,b,NAME,detail=True)
                    row["name"] = name
                    slow, = row["separate_slow"]
                    assert any(label==slow[0] for _,_,label in row["edges"])
                    assert first["object"]!=row["object"]
                    after.append(row)
    assert before==(HERE/"objects.jsonl").read_text().splitlines()
    for row in after:
        print(json.dumps(row,sort_keys=True))


if __name__=="__main__":
    ap = ArgumentParser()
    ap.add_argument("folder",type=Path)
    ap.add_argument("--check",nargs=2,metavar=("FORM","VECTORS"))
    opt = ap.parse_args()
    if not __debug__:
        ap.error("keep assertions")
    if opt.check:
        name,folder = opt.check
        assert name in ARMS
        inputs(name,Path(folder),opt.folder/name)
    else:
        scan(opt.folder)
