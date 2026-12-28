"""Measure both persistent Python and fresh interpreter paths with disjoint replies."""
from argparse import ArgumentParser
import csv
from itertools import permutations
import os
from pathlib import Path
from random import Random
from statistics import median, quantiles
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from rcs_price import MODES, HERE, command, digest, pairs
import reader
import rcs_packet as packet

SEEDS = (28203,28204)
ROOT = HERE.parents[2]
FIELDS = "seed case commit runner round position mode hash ns".split()


def cases():
    main = [item for item in pairs() if item[0]=="versions"]
    assert len(main)==54
    for name,item in (("first",main[0]),("largest",max(main,key=lambda x: sum(len(v) for _,v in x[3])))):
        yield name,item[1],item[3]


def plan(seed):
    rng = Random(seed)
    for j in range(5):
        orders = list(permutations(MODES))
        rng.shuffle(orders)
        for k,order in enumerate(orders):
            for position,mode in enumerate(order):
                yield j*6+k,position,mode


def reply(mode,files):
    if mode=="align":
        return reader.encode(files,align=True)
    return (packet.encode if mode=="force" else packet.choose)(files)


def measure(paths,runner,mode):
    if runner=="resident":
        start = perf_counter_ns()
        body = reply(mode,reader.read(paths))
        elapsed = perf_counter_ns()-start
    else:
        script,*flags = command(mode)
        call = [sys.executable,"-B",ROOT/script,*flags,*paths]
        start = perf_counter_ns()
        proc = sp.run(call,capture_output=True,timeout=10)
        elapsed = perf_counter_ns()-start
        assert proc.returncode==0 and not proc.stderr
        body = proc.stdout
    return body,elapsed


def collect(writer):
    assert os.sched_getaffinity(0)=={0}
    original = Path.cwd()
    writer.writerow(FIELDS)
    for seed in SEEDS:
        for name,commit,files in cases():
            outputs = {mode:reply(mode,files) for mode in MODES}
            paths = [k for k,_ in files]
            with TemporaryDirectory() as work:
                os.chdir(work)
                try:
                    for k,v in files:
                        p = Path(k)
                        assert not p.is_absolute() and ".." not in p.parts
                        p.parent.mkdir(parents=True,exist_ok=True)
                        p.write_bytes(v)
                    for runner in ("resident","cold"):
                        for mode in MODES:
                            assert measure(paths,runner,mode)[0]==outputs[mode]
                        for triplet,position,mode in plan(seed):
                            wire,elapsed = measure(paths,runner,mode)
                            assert wire==outputs[mode]
                            writer.writerow((seed,name,commit,runner,triplet,position,mode,digest(wire),elapsed))
                finally:
                    os.chdir(original)


def replay(path):
    with path.open(newline="") as stream:
        r = csv.reader(stream)
        assert next(r)==FIELDS
        for seed in SEEDS:
            for name,commit,files in cases():
                checks = {mode:digest(reply(mode,files)) for mode in MODES}
                for runner in ("resident","cold"):
                    values = {mode:[] for mode in MODES}
                    for triplet,position,mode in plan(seed):
                        row = next(r)
                        assert row[:-1]==list(map(str,(seed,name,commit,runner,triplet,position,mode,checks[mode])))
                        assert int(row[-1])>0
                        values[mode].append(int(row[-1])/1e6)
                    for mode,times in values.items():
                        assert len(times)==30
                        q = quantiles(times,method="inclusive")
                        ratio = median(x/y for x,y in zip(times,values["align"],strict=True))
                        print(seed,name,runner,mode,*(f"{v:.4f}" for v in [*q,ratio]))
        assert next(r,None) is None


if __name__=="__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--new",type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.new:
        with args.new.open("x",newline="") as out:
            collect(csv.writer(out,lineterminator="\n"))
    replay(args.new or HERE/"rcs_times.csv")
