"""Measure the standalone emit processes. Rebuild both variants from the same seed."""
import argparse
import csv
from itertools import product
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median, quantiles
import subprocess as sp
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from profile_cost import documents, LARGE, PROFILES, CC, HERE
from native_time import validate, stamp
import driver_time as driver

SEEDS = (28193,28194)
ROUNDS = 128
EXTRA = ("owner_unified","counter_unified")
MAIN = (*LARGE,*EXTRA)
FIELDS = "round profile cc input variant ba left_ns right_ns left_kib right_kib".split()


def inputs():
    docs = documents()
    for profile in PROFILES:
        raw = docs[profile+"_src"][0]+(HERE/"native_check.nova").read_bytes()
        assert len(raw)<=131072
        docs[profile+"_unified"] = raw,"ok"
    assert len(docs)==22 and len(MAIN)==8
    return docs


def plan(names, seed):
    rng = Random(seed)
    keys = list(product(PROFILES, CC, names, ("control","unified")))
    flips = {}
    for key in keys:
        directions = [0,1]*(ROUNDS//2)
        rng.shuffle(directions)
        flips[key] = directions
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for key in keys:
            yield (i,*key,flips[key][i])


def build(root, kits, docs):
    sp.run(["gcc","-O2","-std=c11",HERE/"driver_meter.c","-o",root/"meter"],check=True)
    stats = {}
    for profile,cc in product(PROFILES, CC):
        kit = kits/(profile+"-"+cc)
        sp.run(["sha256sum","-c","--quiet","--strict","SHA256SUMS"],cwd=kit,check=True)
        for mode in ("original","unified"):
            tag = "_".join((profile,cc,mode))
            d = root/tag
            d.mkdir()
            script = 'source ./variant_chain.sh; b4_stage_variant "$1" "$2" "$3/emit" "$4" "$3/prefix.h" 0 "$5"'
            start = perf_counter_ns()
            sp.run(["bash","-euo","pipefail","-c",script,"variant",profile,cc,kit,d,
                    "unified" if mode=="unified" else ""],cwd=HERE,check=True)
            elapsed = perf_counter_ns()-start
            src = (d/"generator.nova").read_bytes()
            assert src==docs[profile+("_src" if mode=="original" else "_unified")][0]
            exe = d/"kit"/"emit"
            if mode=="original":
                assert exe.read_bytes()==(kit/"emit").read_bytes()
            for name in ("check","prefix.h","c11.sh"):
                assert (d/"kit"/name).read_bytes()==(kit/name).read_bytes()
            (root/(tag+"-quiet")).symlink_to(exe)
            stats[tag] = dict(seed=stamp((kit/"emit").read_bytes()),binary=stamp(exe.read_bytes()),
                              size=exe.stat().st_size,build_ns=elapsed,source=stamp(src),
                              prior=(kit/"SHA256SUMS").read_text(),
                              manifest=(d/"kit"/"SHA256SUMS").read_text())
    return stats


def point(root, profile, cc, name, mode):
    return driver.sample(root,name,"_".join((profile,cc,mode))+"-json")


def warm(root,docs):
    replies,meta = {},{}
    for name,(raw,code) in docs.items():
        (root/name).write_bytes(raw)
        entry = meta[name] = dict(source=stamp(raw),status=code)
        for profile,cc,mode in product(PROFILES,CC,("original","unified")):
            _,_,out = point(root,profile,cc,name,mode)
            validate(raw,code,"emit",out)
            assert replies.setdefault((name,profile),out)==out, (profile,cc,name,mode)
            entry[profile] = [out[0],stamp(out[1]),stamp(out[2])]
    return replies,meta


def run(folder,kits,seed):
    assert os.sched_getaffinity(0)=={0}
    revision = driver.revision(HERE)
    folder.mkdir()
    with TemporaryDirectory() as work:
        root = Path(work)
        docs = inputs()
        stats = build(root,kits,docs)
        replies,info = warm(root,docs)
        meta = dict(revision=revision,seed=seed,inputs=info,builds=stats,
                    cpu=sorted(os.sched_getaffinity(0)),system=platform.platform(),
                    meter=stamp((root/"meter").read_bytes()),
                    compilers=[sp.check_output([cc,"--version"],text=True).splitlines()[0] for cc in CC])
        (folder/"builds.json").write_text(json.dumps(meta,indent=1)+"\n")
        with (folder/"raw.csv").open("x",newline="") as stream:
            writer = csv.writer(stream,lineterminator="\n")
            writer.writerow(FIELDS)
            for args in plan(docs,seed):
                i,profile,cc,name,mode,ba = args
                values = [None,None]
                for index in (ba,1-ba):
                    variant = "unified" if index and mode=="unified" else "original"
                    ns,rss,result = point(root,profile,cc,name,variant)
                    assert result==replies[name,profile] and ns>0 and rss>=0
                    values[index] = ns,rss
                (a,x),(b,y) = values
                writer.writerow((*args,a,b,x,y))
    assert driver.revision(HERE)==revision


def read(folder,seed,docs):
    meta = json.loads((folder/"builds.json").read_text())
    assert meta["seed"]==seed and meta["cpu"]==[0]
    assert list(meta["inputs"])==list(docs)
    for name,(raw,code) in docs.items():
        info = meta["inputs"][name]
        assert info["source"]==stamp(raw) and info["status"]==code
    tags = set()
    for profile,cc in product(PROFILES, CC):
        for mode, suffix in (("original", "_src"), ("unified", "_unified")):
            key = "_".join((profile,cc,mode))
            tags.add(key)
            b = meta["builds"][key]
            assert min(b["size"], b["build_ns"]) > 0
            assert b["source"] == stamp(docs[profile+suffix][0])
            assert b["size"]==b["binary"][0] and len(bytes.fromhex(b["binary"][1])) == 32
            assert b["prior"].startswith(b["seed"][1]+"  emit\n")
            if mode=="original":
                assert b["seed"] == b["binary"]
                old = b["prior"]
            assert old == b["prior"]
            expected = old.splitlines()[:4]
            assert [v.split()[1] for v in expected] == ["emit","check","prefix.h","c11.sh"]
            expected[0] = b["binary"][1]+"  emit"
            assert b["manifest"] == "\n".join(expected)+"\n"
    assert tags == set(meta["builds"])
    groups = {}
    with (folder/"raw.csv").open(newline="") as stream:
        rows = csv.reader(stream)
        assert next(rows)==FIELDS
        for row,args in zip(rows,plan(docs,seed),strict=True):
            assert row[:6]==list(map(str,args)),(args,row[:6])
            a,b,x,y = map(int,row[6:])
            assert min(a,b)>0 and min(x,y)>=0
            groups.setdefault(args[1:-1],[]).append((b/a,args[-1],b-a,x,y,a,b))
    return groups,meta


def report(parent,details=False):
    docs = inputs()
    last = None
    for folder,seed in zip(("first","repeat"),SEEDS,strict=True):
        groups,meta = read(parent/folder,seed,docs)
        if last:
            for field in ("inputs","revision","meter","system","compilers"):
                assert last[field]==meta[field]
            for key,b in meta["builds"].items():
                for field in ("prior","manifest","size"):
                    assert b[field]==last["builds"][key][field]
        last = meta
        for key,b in meta["builds"].items():
            print(seed,key,b["size"],round(b["build_ns"]/1e9,3))
        for tier,names in (("main", MAIN),("others",[name for name in docs if name not in MAIN])):
            good = noise = zeros = 0
            bounds = []
            for profile,cc,name in product(PROFILES,CC,names):
                key=profile,cc,name
                rows=groups[(*key,"unified")]
                ctl=median(v[0] for v in groups[(*key,"control")])
                ratios,order,diff,x,y,a,b = zip(*rows)
                assert len(rows)==ROUNDS and sum(order)==ROUNDS//2
                q1,mid,q3 = quantiles(ratios,method="inclusive")
                ab,ba = (median(v[0] for v in rows if v[1]==flag) for flag in (0,1))
                peak = max(y)
                mem = median(j-i for i,j in zip(x,y))
                marginal = median(y)-median(x)
                measured = min(x)>0 and min(y)>0
                delta = median(diff)/1e6
                noisy = not .95<=ctl<=1.05
                passed = (measured and not noisy and max(mid,ab,ba)<=1.1
                          and max(mem,marginal)<=8192 and peak<=65536
                          if tier=="main" else delta<=.5)
                good += passed
                noise += noisy
                zeros += sum(v==0 for v in (*x,*y))
                bounds.append((mid,max(ab,ba),delta,mem,marginal,peak))
                if details or not passed:
                    print(seed,*key,*(f"{v:.6f}" for v in (ctl,q1,mid,q3,ab,ba,delta)),
                          mem,marginal,peak,sum(v<1 for v in ratios),median(a),median(b),passed)
            print(seed,tier,good,len(bounds),"noise",noise,"rss_zero",zeros,
                  "ranges",*(f"{min(v):.5f}…{max(v):.5f}" for v in zip(*bounds)))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=HERE/"unify-cost")
    parser.add_argument("--kits",type=Path)
    parser.add_argument("--seed",type=int,choices=SEEDS)
    parser.add_argument("--details",action="store_true")
    args=parser.parse_args()
    if not __debug__ or (args.kits is None)!=(args.seed is None):
        parser.error("keep assertions, pair --kits with --seed")
    if args.kits:
        run(args.root.resolve(),args.kits.resolve(),args.seed)
    else:
        report(args.root,args.details)
