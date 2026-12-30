"""Isolate if-then vs add-flag for the two byte-only table baselines."""
from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
import re
from statistics import median
import subprocess as sp
from shutil import which
from tempfile import TemporaryDirectory
from unittest.mock import patch

from controls import old, cases, CC, HERE, frame, inputs, digest
from timing import original, PARTS, SEEDS as PREVIOUS

SEEDS = 29255,29256
BASE = old.MANUAL
ALL = (*BASE,*("if_"+n for n in BASE))
PROBE = """
int main(void) {
    for (size_t i = 0; i < 256; ++i) {
        const ByteInfo k = category[i];
        if (k.digit > 1 || k.upper > 1 || k.lower > 1 || k.underscore > 1 || k.blank > 1)
            return 1;
    }
    return 0;
}
"""


def sources():
    before = old.sources()[0]
    raw = {n:before[n] for n in BASE}
    for n in BASE:
        text = raw[n]
        for field in ("digit","upper","lower","underscore","blank"):
            name = field+("s" if field in ("digit","underscore","blank") else "")
            line = f"s->{name} += kind.{field};"
            assert text.count(line)==1
            text = text.replace(line,f"if (kind.{field}) ++s->{name};")
        raw["if_"+n] = text
    return raw


def frozen():
    refs = {}
    for seed in PREVIOUS:
        for r in old.table(HERE/"runs"/f"builds-{seed}.csv"):
            if r["name"] in BASE:
                key = r["cc"],r["name"]
                data = {k:r[k] for k in ("object","sha","source")}
                assert refs.setdefault(key,data)==data
    assert len(refs)==4
    return refs


def machine(wd,cc,n,raw,refs,*,verify=False,san=False):
    data = old.build(wd,cc,n,raw[n],verify=verify,san=san)
    if n in BASE:
        assert data["source"]==refs[cc,n]["source"]
        if not san:
            assert data["object"]==refs[cc,n]["object"]
        if not verify:
            assert data["sha"]==refs[cc,n]["sha"]
    return data


def validate():
    raw,refs = sources(),frozen()
    feed,reply = cases()
    for cc in CC:
        with TemporaryDirectory() as work:
            wd = Path(work)
            (wd/"probe.c").write_text(raw["inplace"]+PROBE)
            old.run(wd,cc,"-std=c11","-O0","probe.c","-o","probe")
            old.run(wd,"./probe")
            for n in ALL:
                for san in (False,True):
                    data = machine(wd,cc,n,raw,refs,verify=True,san=san)
                    p = sp.run([wd/"exec"],input=feed,cwd=wd,capture_output=True,timeout=60,env=old.CHECK_ENV)
                    assert not p.returncode and not p.stderr and p.stdout==reply,(n,cc,p.stderr[:500])
                    row = dict(cc=cc,name=n,san=san,cases=70,reply=digest(reply),source=data["source"])
                    if not san:
                        ops = old.run(wd,"objdump","-d","--no-show-raw-insn","solution.o")
                        jumps = re.findall(r"^\s*[0-9a-f]+:\s+(j[a-z]+)\s",ops,re.M)
                        row.update(text=data["text"],object=data["object"],
                                   jumps=dict(Counter(jumps)),conditional=sum(op!="jmp" for op in jumps))
                    print(json.dumps(row,sort_keys=True),flush=True)


def checked():
    rows = [json.loads(l) for l in (HERE/"increment.jsonl").read_text().splitlines()]
    raw,refs = sources(),frozen()
    reply = digest(cases()[1])
    objects = {}
    expected = ((cc,n,san) for cc in CC for n in ALL for san in (False,True))
    for (cc,n,san),row in zip(expected,rows,strict=True):
        assert (row["cc"],row["name"],row["san"])==(cc,n,san)
        assert row["source"]==digest(raw[n].encode()) and row["cases"]==70 and row["reply"]==reply
        if not san:
            objects[cc,n] = row["object"]
            if n in BASE:
                assert row["object"]==refs[cc,n]["object"]
    assert any(objects[c,n]!=objects[c,"if_"+n] for c in CC for n in BASE)
    return raw,refs,objects


def groups():
    return [(cc,p,a,n) for cc in CC for p in PARTS for a in BASE for n in (a,"if_"+a)]


def schedule(seed):
    with patch.object(original,"groups",groups):
        yield from original.schedule(seed)


def series(folder,wd,seed,raw,refs,objects):
    tool = old.meter(wd)
    fixtures = {}
    for part,text in inputs().items():
        data,answer = frame(text)
        path = wd/part
        path.write_bytes(data)
        fixtures[part] = path,answer
    builds,warm,pairs,exes = [],[],[],{}
    for cc in CC:
        for n in ALL:
            info = machine(wd,cc,n,raw,refs)
            assert info["object"]==objects[cc,n]
            builds.append(dict(cc=cc,name=n,sha=info["sha"],object=info["object"],ns=info["build_ns"]))
            exe = exes[cc,n] = wd/(cc+"-"+n)
            (wd/"exec").rename(exe)
            for part in PARTS:
                ns,wall,kib = old.sample(tool,exe,fixtures[part])
                warm.append(dict(cc=cc,name=n,part=part,ns=ns,wall=wall,kib=kib))
    for s,i,cc,p,a,b,o in schedule(seed):
        which = dict(A=a,B=b)
        pair = {k:old.sample(tool,exes[cc,which[k]],fixtures[p]) for k in o}
        row = dict(seed=s,round=i,cc=cc,part=p,base=a,name=b,order=o)
        for k in ("A","B"):
            row.update(zip((k+"_ns",k+"_wall",k+"_kib"),pair[k],strict=True))
        pairs.append(row)
    for name,rows in (("builds",builds),("warm",warm),("pairs",pairs)):
        old.save_csv(folder/f"{name}-{seed}.csv",rows)


def environment():
    base = json.loads((HERE/"runs/env.json").read_text())
    tools = {n:digest(Path(which(n)).read_bytes()) for n in ("gcc","clang","ld","python3")}
    assert all(base["tools"][k]==v for k,v in tools.items())
    cpu = Path("/proc/cpuinfo").read_text().split("model name")[1].splitlines()[0].strip()
    assert base["cpu"]==cpu
    return dict(cpu=cpu,tools=tools,checks=digest((HERE/"increment.jsonl").read_bytes()))


def measure(folder):
    assert os.sched_getaffinity(0)=={0} and not old.run(HERE,"git","status","--porcelain")
    raw,refs,objects = checked()
    meta = dict(start=old.stamp(),environment=environment(),affinity=[0],revision=old.run(HERE,"git","rev-parse","HEAD").strip())
    folder.mkdir()
    for seed in SEEDS:
        with TemporaryDirectory() as tmp:
            series(folder,Path(tmp),seed,raw,refs,objects)
    meta["end"] = old.stamp()
    (folder/"env.json").write_text(json.dumps(meta,sort_keys=True)+"\n")


def report(folder):
    raw,refs,objects = checked()
    meta = json.loads((folder/"env.json").read_text())
    assert meta["start"]<meta["end"] and meta["affinity"]==[0]
    assert meta["environment"]["checks"]==digest((HERE/"increment.jsonl").read_bytes())
    previous = json.loads((HERE/"runs/env.json").read_text())
    assert meta["environment"]["cpu"]==previous["cpu"]
    assert all(previous["tools"][k]==v for k,v in meta["environment"]["tools"].items())
    keys = [(cc,n) for cc in CC for n in ALL]
    data,hashes = [],{}
    for seed in SEEDS:
        for (cc,n),row in zip(keys,old.table(folder/f"builds-{seed}.csv"),strict=True):
            assert (row["cc"],row["name"])==(cc,n) and int(row["ns"])>0
            assert row["object"]==objects[cc,n] and re.fullmatch("[0-9a-f]{64}",row["sha"])
            assert hashes.setdefault((cc,n),row["sha"])==row["sha"]
            if n in BASE:
                assert row["sha"]==refs[cc,n]["sha"]
        peaks = {(cc,n,p):[] for cc,n in keys for p in PARTS}
        for key,row in zip(peaks,old.table(folder/f"warm-{seed}.csv"),strict=True):
            assert tuple(row.values())[:3]==key and 0<int(row["ns"])<=int(row["wall"])
            peaks[key].append(int(row["kib"]))
        ratios = {(k,o):[] for k in groups() for o in ("AB","BA")}
        for line,row in zip(schedule(seed),old.table(folder/f"pairs-{seed}.csv"),strict=True):
            assert list(row.values())[:7]==list(map(str,line))
            _,_,cc,p,a,n,o = line
            for side,arm in (("A",a),("B",n)):
                assert 0<int(row[side+"_ns"])<=int(row[side+"_wall"])
                peaks[cc,arm,p].append(int(row[side+"_kib"]))
            ratios[(cc,p,a,n),o].append(int(row["B_ns"])/int(row["A_ns"]))
        for key in groups():
            cc,p,a,n = key
            ab,ba = ratios[key,"AB"],ratios[key,"BA"]
            assert len(ab)==len(ba)==15
            rss = peaks[cc,n,p]+peaks[cc,a,p]
            mid = median(ab+ba)
            passed = .95<=mid<=1.05 if n==a else p=="source" or mid>=1.10
            data.append(dict(seed=seed,cc=cc,part=p,base=a,name=n,ratio=mid,AB=median(ab),BA=median(ba),
                             peak=max(rss),missing=rss.count(0),passed=passed and 0<min(rss)<=max(rss)<=32768))
    assert len(data)==32
    return data


if __name__=="__main__":
    p = ArgumentParser()
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check",action="store_true")
    mode.add_argument("--measure",type=Path)
    mode.add_argument("--report",type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.check:
        validate()
    elif args.measure:
        measure(args.measure)
    else:
        import csv
        import sys
        data = report(args.report)
        writer = csv.DictWriter(sys.stdout,fieldnames=data[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
