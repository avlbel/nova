"""Charge writing the final private generator, with or without the two emit calls."""
from argparse import ArgumentParser
import csv
from itertools import product
import os
from pathlib import Path
from random import Random
from statistics import median, quantiles
import subprocess as sp
from tempfile import TemporaryDirectory
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
POLL = (28205,28206)
SEEDS = (28207,28208)
INSTALL = (28209,28210)
MODES = ("owner","counter")
CC = ("gcc","clang")
FIELDS = "seed round profile cc split ba size packed base_ns new_ns".split()


def sources(d,profile,split):
    d.mkdir()
    script = """
    source "./${1}_sources.sh"
    "${1}_sources" "$2"
    if [[ $3 == 1 ]]; then
        source ./split_sources.sh
        split_sources "$2"
    fi
    """
    sp.run(["bash","-euo","pipefail","-c",script,"variants",profile,d,str(split)],cwd=HERE,check=True)
    return d/"generator.nova"


def emit(seed,src):
    return sp.run([seed,"--diagnostics=json"],input=src,capture_output=True,check=True,timeout=15).stdout


def write(seed,raw,d,packed):
    command = ('source ./column_pack.sh; column_pack "$1" "$2" "$3" > "$4"' if packed
               else 'cat "$2" > "$4"')
    target = d/"out"
    start = perf_counter_ns()
    sp.run(["bash","-euo","pipefail","-c",command,"copy",seed,raw,d/"stage",target],
           cwd=HERE,check=True)
    return perf_counter_ns()-start,target.read_bytes()


def plan(seed):
    rng = Random(seed)
    roles = list(product(MODES,CC,(0,1)))
    order = {k:rng.sample([0,1]*15,30) for k in roles}
    for i in range(30):
        rng.shuffle(roles)
        for k in roles:
            yield seed,i,*k,order[k][i]


def run(kits,writer,seeds):
    assert os.sched_getaffinity(0)=={0}
    writer.writerow(FIELDS)
    for seed in seeds:
        with TemporaryDirectory() as work:
            root = Path(work)
            data = {}
            for m,cc,split in product(MODES,CC,(0,1)):
                folder = root/(m+cc+str(split))
                src = sources(folder,m,split)
                kit = kits/(m+"-"+cc)
                sp.run(["sha256sum","-c","--quiet","--strict","SHA256SUMS"],cwd=kit,check=True)
                exe = kit/"emit"
                old = write(exe,src,folder,False)[1]
                new = write(exe,src,folder,True)[1]
                assert old==src.read_bytes() and emit(exe,old)==emit(exe,new)
                data[m,cc,split] = exe,src,old,new
            for event in plan(seed):
                _,i,m,cc,split,ba = event
                exe,src,old,new = data[m,cc,split]
                times = [0,0]
                with TemporaryDirectory(dir=root) as run_dir:
                    for side in (ba,1-ba):
                        ns,body = write(exe,src,Path(run_dir),side)
                        assert body==(old,new)[side]
                        times[side]=ns
                writer.writerow((*event,len(old),len(new),*times))


def review(path,seeds=SEEDS):
    sizes = {}
    with path.open(newline="") as stream:
        r = csv.reader(stream)
        assert next(r)==FIELDS
        for seed in seeds:
            series = {}
            for event in plan(seed):
                row = next(r)
                assert row[:6]==[str(v) for v in event]
                _,_,m,cc,split,ba = event
                a,b,x,y = map(int,row[6:])
                assert min(a,b,x,y)>0 and a<=131072
                assert sizes.setdefault((m,split),(a,b))==(a,b)
                series.setdefault((m,cc,split),[]).append((ba,x/1e6,y/1e6,(y-x)/1e6))
            for key,rows in sorted(series.items()):
                ba,base,new,delta = zip(*rows)
                assert sum(ba)==15 and len(rows)==30
                a,b = sizes[key[0],key[2]]
                q=quantiles(delta,method="inclusive")
                directions = [median(r[3] for r in rows if r[0]==v) for v in (0,1)]
                print(seed,*key,a,b,a-b,131072-b,
                      *(f"{v:.4f}" for v in (median(base),median(new),*q,*directions)),
                      a-b>=8192 and 131072-b>=16384 and median(delta)<=100)
        assert next(r,None) is None


if __name__=="__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--kits",type=Path)
    p.add_argument("--new",type=Path)
    p.add_argument("--install",action="store_true",
                   help="review the additional audit or run the installed algorithm")
    args = p.parse_args()
    if not __debug__ or bool(args.kits)!=bool(args.new):
        p.error("keep assertions, pair --kits with --new")
    if args.new:
        if not args.install:
            p.error("use --install for new timings, historical algorithm at 47ae0087")
        with args.new.open("x",newline="") as out:
            run(args.kits.resolve(),csv.writer(out,lineterminator="\n"),INSTALL)
    if args.install:
        review(args.new or HERE/"column-installed.csv",INSTALL)
    else:
        review(HERE/"column-poll.csv",POLL)
        review(HERE/"column-cost.csv")
