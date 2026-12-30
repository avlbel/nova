"""Exploratory partitions of the measured controls, never used for acceptance."""
from collections import defaultdict
import csv
from fractions import Fraction
from pathlib import Path
from statistics import median

HOME = Path(__file__).resolve().parent


def controls(root,seed):
    pairs = defaultdict(list)
    with (root/f"pairs-{seed}.csv").open() as stream:
        for r in csv.DictReader(stream):
            if r["a"]==r["b"]:
                key = tuple(r[k] for k in ("task","cc","block","part","a","order"))
                pairs[key].append(Fraction(int(r["b_ns"]),int(r["a_ns"])))
    return pairs


def check(pairs,width):
    groups = {k[:-1] for k in pairs}
    assert len(groups)==48 and len(pairs)==96 and all(len(v)==48 for v in pairs.values())
    half = width//2
    for start in range(0,48,half):
        bad = 0
        for key in groups:
            ratios = [v for order in ("AB","BA") for v in pairs[*key,order][start:start+half]]
            assert len(ratios)==width
            bad += not Fraction(95,100)<=median(ratios)<=Fraction(105,100)
        yield bad


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    for seed in (30103,30104):
        rows = controls(HOME/"data/timings",seed)
        for width in (24,48,96):
            print(seed,width,*check(rows,width))
    for root,seeds in ((HOME.parent/"bound/timings",(29263,29264)),
                       (HOME/"data/pilot",(30101,30102)),(HOME/"data/timings",(30103,30104))):
        for seed in seeds:
            spread = sorted(max(r,1/r) for group in controls(root,seed).values() for r in group)
            print(seed,len(spread),round(float(median(spread)),4),
                  round(float(spread[(9*len(spread)-1)//10]),4))
