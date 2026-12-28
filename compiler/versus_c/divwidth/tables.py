"""Condensed tables. Always report excluded cells, no best-of-series choice."""
from collections import defaultdict
from statistics import median

from replay import HERE, SEEDS, replay, summarize, WRAP, REFS
from build import MODES, FOREIGN, CCS


def speed(rows):
    if not rows:
        return "—"
    vals = [row["mid"] for row in rows]
    return f"{min(vals):.3f}…{max(vals):.3f}"


def main():
    buckets = defaultdict(list)
    same = []
    peak = 0
    for series,seed in zip(("first","repeat"), SEEDS, strict=True):
        groups, _ = replay(HERE/series, seed)
        data = {k:summarize(rows) for k,rows in groups.items()}
        for (cc,t,n,w,l,r),row in data.items():
            ctrls = []
            if l in REFS:
                ctrls.append(data[cc,WRAP.get(t,t),n,w,"c","c"])
            if r in MODES:
                ctrls.append(data[cc,t,n,w,"base","base"])
            assert ctrls
            valid = all(.95<=v["mid"]<=1.05 for v in ctrls)
            peak = max(peak,row["peak_a"],row["peak_b"])
            if l==r:
                same.append(valid)
            buckets[cc,t,n>=4096,l,r].append((valid,row))
    print("controls",sum(same),"/",len(same),"peak",peak)
    for cc in CCS:
        for t in WRAP:
            for long in (True,False):
                for l in (("base", *REFS) if long else ("base",)):
                    for r in (MODES[1:] if l=="base" else MODES):
                        rows = buckets[cc,t,long,l,r]
                        ok = [v for valid,v in rows if valid]
                        bound = (0.95 if long else 1.05) if l=="base" else 1.10
                        passed = sum(v["mid"]<=bound for v in ok)
                        stable = sum(max(v["mid"],v["ab"],v["ba"])<=bound for v in ok)
                        print(cc,t,"long" if long else "short",l,r,len(rows),len(ok),
                              speed(ok),passed,stable)
    for mode in ("ready",*FOREIGN):
        for task in ("world","queue"):
            ok = [row for valid,row in buckets["gcc",task,True,"c",mode] if valid]
            print(task,mode,len(ok),speed(ok),f'{median(v["mid"] for v in ok):.3f}')


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
