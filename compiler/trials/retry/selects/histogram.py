"""C-only diagnostic. Keep byte-table stride and word/line logic, add one unused bin."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from itertools import product
import json
import os
from pathlib import Path
from statistics import median
import subprocess as sp
from tempfile import TemporaryDirectory
from unittest.mock import patch

from select_trial import base, HERE, old, SEEDS as PREVIOUS, ct
import increment as inc
from model import digest, PARTS

NAMES = ("digits","upper","lower","underscores","blanks")
BASE = old.MANUAL
ALL = (*BASE,*("hist_"+n for n in BASE))
SEEDS = 30147,30148


def histogram(text):
    def edit(a,b):
        nonlocal text
        assert text.count(a)==1,a
        text = text.replace(a,b)
    edit("digit, upper, lower, underscore, blank, in_word","index, padding[4], in_word")
    edit("in_word, digits, upper, lower, underscores, blanks, high","in_word, hist[6], high")
    for i,(name,field) in enumerate(zip(NAMES,("digit","upper","lower","underscore","blank")),1):
        edit("."+field+" = 1",f".index = {i}")
        edit(f"    s->{name} += kind.{field};\n","    ++s->hist[kind.index];\n" if i==1 else "")
        edit(f"= s.{name};",f"= s.hist[{i}];")
    return text


def sources():
    raw = old.sources()[0]
    return {n:raw[n] if n in BASE else histogram(raw[n[5:]]) for n in ALL}


def frozen():
    refs = {}
    for seed in PREVIOUS:
        for r in old.table(HERE/f"runs/builds-{seed}.csv"):
            if r["name"] in BASE:
                key = r["cc"],r["name"]
                item = {k:r[k] for k in ("source","object","sha")}
                assert refs.setdefault(key,item)==item
    assert len(refs)==4
    return refs


def probe(wd,cc,text,hist):
    fields = "index" if hist else "digit+2*b.upper+3*b.lower+4*b.underscore+5*b.blank"
    code = text+"""
#include <stdio.h>
int main(void) {
    _Static_assert(sizeof(ByteInfo)==6 && offsetof(ByteInfo,in_word)==5,"layout");
    printf("%zu %zu\\n",sizeof(Stats),sizeof(category));
    for (size_t i=0;i<256;i++) {
        ByteInfo b=category[i];
        printf("%u %u\\n",(unsigned)(b."""+fields+"""),(unsigned)b.in_word);
    }
}
"""
    (wd/"probe.c").write_text(code)
    old.run(wd,cc,"-std=c11","-O0","probe.c","-o","probe")
    lines = old.run(wd,"./probe").splitlines()
    size,table = map(int,lines[0].split())
    assert table==1536 and size==(136 if hist else 128)
    for i,line in zip(range(256),lines[1:],strict=True):
        expected = 1 if 48<=i<=57 else 2 if 65<=i<=90 else 3 if 97<=i<=122 else (
            4 if i==95 else 5 if i in (9,32) else 0)
        assert tuple(map(int,line.split()))==(expected,int(1<=expected<=4))
    return size,table


def validate():
    raw,refs = sources(),frozen()
    feed,reply = base.cases()
    for cc,n in product(base.CC,ALL):
        with TemporaryDirectory() as work:
            wd = Path(work)
            size,table = probe(wd,cc,raw[n],n not in BASE)
            for san in (False,True):
                data = inc.machine(wd,cc,n,raw,refs,verify=True,san=san)
                p = sp.run([wd/"exec"],input=feed,cwd=wd,capture_output=True,env=old.CHECK_ENV,timeout=60)
                assert not p.returncode and not p.stderr and p.stdout==reply
                row = dict(cc=cc,name=n,san=san,source=data["source"],state=size,table=table,
                           cases=70,reply=digest(reply))
                if not san:
                    row.update(text=data["text"],object=data["object"])
                print(json.dumps(row,sort_keys=True),flush=True)


def checked():
    rows = (HERE/"histogram.jsonl").read_text().splitlines()
    raw,refs,objects = sources(),frozen(),{}
    reply = digest(base.cases()[1])
    for key,line in zip(product(base.CC,ALL,(False,True)),rows,strict=True):
        cc,n,san = key
        r = json.loads(line)
        assert key==(r["cc"],r["name"],r["san"])
        assert r["source"]==digest(raw[n].encode()) and r["reply"]==reply and r["cases"]==70
        assert r["table"]==1536 and r["state"]==(128 if n in BASE else 136)
        if not san:
            objects[cc,n] = r["object"]
            if n in BASE:
                assert r["object"]==refs[cc,n]["object"] and r["source"]==refs[cc,n]["source"]
    return raw,refs,objects


def groups():
    return [(cc,p,a,n) for cc,p,a in product(base.CC,PARTS,BASE) for n in (a,"hist_"+a)]


def schedule(seed):
    with patch.object(ct.matrix,"groups",groups),patch.object(ct,"ROUNDS",64):
        yield from ct.schedule(seed)


def measure(folder):
    assert os.sched_getaffinity(0)=={0} and not old.run(HERE,"git","status","--porcelain")
    raw,refs,objects = checked()
    env = json.loads((HERE/"runs/env.json").read_text())
    tools = {n:digest(Path(inc.which(n)).read_bytes()) for n in ("gcc","clang","python3","ld")}
    assert all(v==env["tools"][k] for k,v in tools.items())
    cpu = Path("/proc/cpuinfo").read_text().split("model name")[1].splitlines()[0].strip()
    assert cpu==env["cpu"]
    folder.mkdir()
    meta = dict(start=old.stamp(),cpu=cpu,tools=tools,affinity=[0],
                checks=digest((HERE/"histogram.jsonl").read_bytes()),
                revision=old.run(HERE,"git","rev-parse","HEAD").strip())
    with patch.multiple(inc,ALL=ALL,schedule=schedule):
        for seed in SEEDS:
            with TemporaryDirectory() as work:
                inc.series(folder,Path(work),seed,raw,refs,objects)
    (folder/"env.json").write_text(json.dumps(dict(meta,end=old.stamp()),sort_keys=True,indent=1)+"\n")


def report(folder):
    _,refs,objects = checked()
    env,meta = (json.loads((d/"env.json").read_text()) for d in (HERE/"runs",folder))
    assert meta["checks"]==digest((HERE/"histogram.jsonl").read_bytes())
    assert meta["start"]<meta["end"] and meta["cpu"]==env["cpu"] and meta["affinity"]==[0]
    assert meta["tools"]=={k:env["tools"][k] for k in ("gcc","clang","python3","ld")}
    hashes,rows = {},[]
    for seed in SEEDS:
        for k,r in zip(product(base.CC,ALL),old.table(folder/f"builds-{seed}.csv"),strict=True):
            assert k==(r["cc"],r["name"]) and r["object"]==objects[k] and int(r["ns"])>0
            assert len(r["sha"])==64 and hashes.setdefault(k,r["sha"])==r["sha"]
            if k in refs:
                assert r["sha"]==refs[k]["sha"]
        rss = defaultdict(list)
        for k,r in zip(product(base.CC,ALL,PARTS),old.table(folder/f"warm-{seed}.csv"),strict=True):
            assert k==(r["cc"],r["name"],r["part"]) and 0<int(r["ns"])<=int(r["wall"])
            rss[k].append(int(r["kib"]))
        ratios,visits = defaultdict(list),Counter()
        for line,r in zip(schedule(seed),old.table(folder/f"pairs-{seed}.csv"),strict=True):
            assert list(r.values())[:7]==list(map(str,line))
            _,i,cc,p,a,n,o = line
            for side,name in (("A",a),("B",n)):
                assert 0<int(r[side+"_ns"])<=int(r[side+"_wall"])
                rss[cc,name,p].append(int(r[side+"_kib"]))
            ratios[cc,p,a,n,o].append(int(r["B_ns"])/int(r["A_ns"]))
            visits[i//8,cc,p,a,n,o] += 1
        assert len(visits)==256 and set(visits.values())=={4}
        for cc,p,a,n in groups():
            ab,ba = (ratios[cc,p,a,n,o] for o in ("AB","BA"))
            assert len(ab)==len(ba)==32
            usage = rss[cc,n,p]+rss[cc,a,p]
            mid = median(ab+ba)
            passed = .95<=mid<=1.05 if n==a else mid<=(.95 if p=="shuffle" else 1.05)
            rows.append(dict(seed=seed,cc=cc,part=p,base=a,name=n,ratio=mid,AB=median(ab),BA=median(ba),
                             peak=max(usage),passed=passed and 0<min(usage)<=max(usage)<=32768))
    assert len(rows)==32
    return rows


if __name__=="__main__":
    p = ArgumentParser()
    p.add_argument("--data",type=Path,default=HERE/"histogram")
    opt = p.add_mutually_exclusive_group()
    opt.add_argument("--measure",type=Path)
    opt.add_argument("--validate",action="store_true")
    opt.add_argument("--out",type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.validate:
        validate()
    elif args.measure:
        measure(args.measure)
    else:
        with TemporaryDirectory() as work:
            rows = report(args.data)
            path = args.out or Path(work)/"histogram.csv"
            old.save_csv(path,rows)
            if not args.out:
                assert path.read_bytes()==(HERE/"histogram.csv").read_bytes()
            print(sum(r["passed"] for r in rows),"of",len(rows))
