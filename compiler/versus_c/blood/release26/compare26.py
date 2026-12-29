"""Reissue readpacks index 0 with two separately verified Blood distributions."""
from argparse import ArgumentParser
from collections import defaultdict
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[2]/"trials/readpacks"))
import runpacks as r

PROGRAMS = r.HERE/"revise/programs.json"
RELEASES = {
    "blood25": ("blood 0.0.25 (store vintage #e480e909)",
                "1b4f8035447afe307ce1c48239579948ddab8b0014e09f44661e7eafd63192de"),
    "blood": ("blood 0.0.26 (#9278c48e, store vintage #33f2e756)",
              "f6f1c44da629d35f7fc79dfb3fe16bbc4ed8aaeaba0877659229b579e2413f40"),
}
SEEDS = dict(first=28222,repeat=28223)
FILES = ("work.a","out.h","adapter.c","driver.o")
BASE_MATRIX, BASE_META, BASE_BUILD = r.matrix, r.metadata, r.build


def matrix(programs):
    apps = {k:v for k,v in BASE_MATRIX(programs).items() if k[2]==0}
    for task in r.native.TASKS:
        apps["blood25",task,0] = apps["blood",task,0]
    assert len(apps)==24
    return apps


def references(mode):
    return ("c","blood25","nova","b4","d78","scaled") if mode=="blood" else ("c",)


def metadata(programs, seed):
    return dict(BASE_META(programs,seed), releases={k:list(v) for k,v in RELEASES.items()},
                selection="revise index 0",wrapper=r.digest(Path(__file__).read_bytes()))


@contextmanager
def experiment():
    with patch.multiple(r, matrix=matrix, metadata=metadata, references=references):
        yield


def collect(kit, old, new, target, second, sanitize):
    products = {}
    def build(kit, folder, key, src, san):
        mode,task,index = key
        if mode not in RELEASES:
            return BASE_BUILD(kit,folder,key,src,san)
        assert not san
        root = old if mode=="blood25" else new
        version,checksum = RELEASES[mode]
        with patch.dict(os.environ,PATH=str(root)+os.pathsep+os.environ["PATH"]):
            assert Path(shutil.which("blood")).resolve()==(root/"blood").resolve()
            assert r.digest((root/"blood").read_bytes())==checksum
            assert sp.check_output(["blood","--version"],text=True).strip()==version
            row = BASE_BUILD(kit,folder,("blood",task,index),src,False)
        assert (folder/"bundle/lib.blood").read_text()==src
        assert (folder/"adapter.c").read_text().count("blood_last_trap_code()")==8
        products[folder.name] = {f:[(folder/f).stat().st_size,r.digest((folder/f).read_bytes())]
                                 for f in FILES}
        return dict(row,mode=mode,name=r.native.name(key))

    with experiment(), patch.object(r,"build",build), patch.dict(
            os.environ,PATH=str(new)+os.pathsep+os.environ["PATH"]):
        r.collect(kit,target,SEEDS["repeat" if second else "first"],sanitize,PROGRAMS)
    if not sanitize:
        with (target/"products.json").open("x") as stream:
            json.dump(products,stream,indent=2)
            stream.write("\n")


def replay(parent, details):
    medians = defaultdict(list)
    identities = {}
    for series,seed in SEEDS.items():
        folder = parent/series
        with experiment():
            stats = r.replay(folder,seed,PROGRAMS,verbose=details)
        previous = r.HERE/"revise"/series
        assert (folder/"inputs.csv").read_bytes()==(previous/"inputs.csv").read_bytes()
        assert json.loads((folder/"env.json").read_text())["versions"]["blood"]==RELEASES["blood"][0]
        events = r.native.read(folder/"timing.csv")
        assert len(stats)==68 and len(events)==2040
        builds = {b["name"]:b for b in r.native.read(folder/"builds.csv")}
        archived = {b["name"]:b for b in r.native.read(previous/"builds.csv")}
        products = json.loads((folder/"products.json").read_text())
        assert set(products)=={f"{mode}_{task}_0" for mode in RELEASES for task in r.native.TASKS}
        for name,build in builds.items():
            prior = archived[name.replace("blood25_", "blood_")]
            assert build["source"]==prior["source"]
            if build["mode"]!="blood" and build["binary"]!=prior["binary"]:
                print("ELF differs from prior",name,series)
            if build["binary"]!=identities.setdefault(name,build["binary"]):
                print("ELF differs between series",name)
            if name in products:
                assert set(products[name])==set(FILES)
                for size,digest in products[name].values():
                    assert size>0 and len(bytes.fromhex(digest))==32
        for task in r.native.TASKS:
            a,b = [f"{mode}_{task}_0" for mode in RELEASES]
            assert builds[a]["source"]==builds[b]["source"]
            assert all(products[a][f]==products[b][f] for f in ("adapter.c","driver.o"))
            print(series,task,"equal ELF",builds[a]["binary"]==builds[b]["binary"],
                  "identical products",[f for f in FILES if products[a][f]==products[b][f]])
        for (m,t,idx,ref,order),(ratio,peak) in stats.items():
            if m=="c" and not .95<=ratio<=1.05:
                print("noise",series,t,order,ratio)
            medians[m,ref,t].append((ratio,peak))
            if m=="blood" and ref in ("blood25","c"):
                data=[e for e in events if e["name"]==r.native.name((m,t,idx)) and
                      e["reference"]==r.native.name((ref,t,0)) and e["order"]==order]
                assert len(data)==30
                print(series,t,order,ref,round(ratio,6),peak,
                      "wins",sum(int(e["ns_app"])<int(e["ns_c"]) for e in data))
    for (m,ref,t),data in sorted(medians.items()):
        ratios,peaks=zip(*data)
        assert len(data)==4
        print(m,ref,t,f"{min(ratios):.6f} {max(ratios):.6f}",max(peaks))
    for ref in ("blood25","c"):
        data=[v for t in r.native.TASKS for v in medians["blood",ref,t]]
        assert len(data)==8
        print(ref,"passed",sum(ratio<=1.10 and peak<=32768 for ratio,peak in data),"/",len(data))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--kit",type=Path)
    p.add_argument("--old",type=Path)
    p.add_argument("--new",type=Path)
    p.add_argument("--output",type=Path)
    p.add_argument("--second",action="store_true")
    p.add_argument("--sanitize",action="store_true")
    p.add_argument("--parent",type=Path,default=HERE)
    p.add_argument("--details",action="store_true")
    a=p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if a.output or a.sanitize:
        if not (a.kit and a.new and a.old) or (a.sanitize and (a.output or a.second)) or a.details:
            p.error("use --kit --new --old and either --sanitize or --output [--second]")
        if a.output and a.output.exists():
            p.error("use a fresh directory")
        collect(a.kit.resolve(),a.old.resolve(),a.new.resolve(),a.output,a.second,a.sanitize)
    else:
        if a.kit or a.new or a.old or a.second:
            p.error("replay takes --parent and --details only")
        replay(a.parent,a.details)
