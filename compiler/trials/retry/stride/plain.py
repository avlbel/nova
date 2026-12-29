"""Use the stock body only for the unproved path. No changes to the first experiment."""
from functools import partial
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os

import protocol as p
from stride import emit
import edge
import edges

HERE = Path(__file__).resolve().parent
NAME = "carry_plain"
ARMS = ("inplace","value","stock","carry","carry_fast",NAME)
ORIGINAL = p.source


def source(task, files, block, name):
    if name != NAME:
        return ORIGINAL(task,files,block,name)
    assert task=="batch"
    text = p.speed.module(task,files[block])
    code,plan = emit(text,task,"carry",plain=True)
    assert plan["stride"] == 2 and plan["index"]==2
    return code+"\n"+p.speed.wrapper(task,True),plan


def unchanged(raw):
    for b in range(6):
        base,previous,now = (raw[b,n] for n in ("stock","carry_fast",NAME))
        header = "S_Wallet fn_batch("
        slow = "static S_Wallet stride_slow_batch("
        # All other functions, the new body and the adapter must remain identical.
        expected = previous.split(slow)[0]+slow+base.split(header)[1].split("\n}\n\nvoid trial")[0]
        expected += "\n}\n"+header+previous.split(header)[1]
        assert previous!=now and expected==now


def augmented():
    raw = dict(p.texts())
    files = p.speed.inputs()
    for b in range(6):
        raw[b,NAME] = source("batch",files,b,NAME)[0]
    unchanged(raw)
    return raw


def clients():
    original = {}
    files = p.speed.inputs()
    with TemporaryDirectory() as work, patch.object(edges,"emit",partial(emit,plain=True)):
        for cc in p.CC:
            for san in (False,True):
                for layout in edges.LAYOUTS:
                    result = edges.check(Path(work),layout,"carry",cc,san)
                    assert original.setdefault(layout,result)==result
                    print(cc,san,*layout,*result,flush=True)
                text,_ = source("batch",files,0,NAME)
                res = edge.run(Path(work),text,cc,san)
                control,_ = source("batch",files,0,"stock")
                assert res == edge.run(Path(work),control,cc,san)
                assert original.setdefault("client",res)==res
                print(cc,san,*res[1:3],flush=True)


def check(vectors, folder):
    folder.mkdir()
    raw,expected = augmented(),p.responses()
    earlier = p.reference(HERE/"checks")
    old = p.build_cost.old
    with TemporaryDirectory() as work, (folder/"checked.jsonl").open("x") as out:
        root = Path(work)
        for cc in p.CC:
            old.caller(root,cc)
            flags = list(p.SAN)
            if cc=="clang" and os.getenv("CLANG_SAN_RESOURCE"):
                flags += ["-resource-dir",os.environ["CLANG_SAN_RESOURCE"]]
            for b in range(6):
                samples = [p.vector("batch",vectors,part,b) for part in ("probe","short","wide")]
                replies = [p.speed.digest(reply) for _,reply in samples]
                assert replies == expected[b]
                row = dict(task="batch",cc=cc,block=b,name=NAME,replies=replies)
                for san in (False,True):
                    with patch.multiple(p.wallet_lab,expanded=p.without_clock,SAN=flags):
                        info = p.compile_one(root,cc,NAME,raw[b,NAME],san)
                    if not san:
                        for f in ("source","object","public","exports","text"):
                            row[f] = info[f]
                        assert row["public"]==26 and row["exports"]==earlier["batch",cc,b,"stock"]["exports"]
                        old.tool(root,cc,"simulate.o","solution.o","-o","simulate","-lm","-ldl","-pthread")
                        sim = old.tool(root,"./simulate")
                        assert sim == old.sim_expected(b)
                        row["simulate"] = p.speed.digest(sim)
                    for data,reply in samples:
                        proc = sp.run([root/"exec"], input=data, capture_output=True, timeout=30,env=p.CHECK_ENV)
                        assert not proc.returncode and not proc.stderr
                        assert proc.stdout==(1).to_bytes(8,"little")+reply*p.bench.N
                print(json.dumps(row,sort_keys=True),file=out,flush=True)


def refs(folder,raw):
    prior = p.reference(HERE/"checks")
    objects = {k:r for k,r in prior.items() if k[-1] in ARMS}
    for l in (folder/"checked.jsonl").read_text().splitlines():
        r = json.loads(l)
        k = t,cc,b,n = r["task"],r["cc"],r["block"],r["name"]
        assert k not in objects and n==NAME
        assert r["simulate"] == p.speed.digest(p.build_cost.old.sim_expected(b))
        assert r["source"] == p.speed.digest(raw[b,n].encode()) and r["text"]>0
        for f in ("exports","public","replies"):
            assert r[f] == prior[t,cc,b,"stock"][f]
        objects[k] = r
    assert set(objects)=={("batch",cc,b,n) for cc in p.CC for b in range(6) for n in ARMS}
    return objects


if __name__=="__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser()
    parser.add_argument("--check",nargs=2,type=Path,metavar=("VECTORS","DEST"))
    opt = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with p.study():
        if opt.check:
            check(*opt.check)
        else:
            clients()
