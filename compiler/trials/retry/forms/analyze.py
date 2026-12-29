"""Reaudit the complete product, both orders and shared build controls."""
from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path
from statistics import median, quantiles

from study import ARMS, CC, COUNT, SEEDS, keys, schedule, source, inputs, PARTS
from wallet_lab import digest
from records import table, save_csv


def summarize(rows):
    ratios = [r[0] for r in rows]
    low, middle, high = quantiles(ratios,method="inclusive")
    assert len(rows)==COUNT
    values = {}
    for order in ["AB","BA"]:
        half = [r[0] for r in rows if r[1]==order]
        assert len(half)==COUNT//2
        values[order] = median(half)
    return dict(q25=low, ratio=middle, q75=high, **values,
                a_ns=median(r[2] for r in rows), b_ns=median(r[3] for r in rows))


def verify(folder):
    files = inputs()
    code = {(b,name):digest(source(files,b,name)[0].encode()) for _,b,name in keys()}
    groups = defaultdict(list)
    elf, exports, text, peak, builds = {}, {}, {}, defaultdict(int), []
    stable, rss = True, True
    for seed in SEEDS:
        for k,r in zip(keys(),table(folder / f"builds-{seed}.csv"),strict=True):
            cc,b,name = k
            assert (r["cc"],int(r["block"]),r["name"],int(r["seed"])) == (*k,seed)
            assert r["source"] == code[b,name] and len(r["sha"])==64
            assert int(r["public"]) == (1 if name in ARMS[:2] else 25)
            key = "c" if name in ARMS[:2] else "nova"
            assert exports.setdefault(key,r["exports"]) == r["exports"]
            stable &= elf.setdefault(k,r["sha"]) == r["sha"]
            text[k] = int(r["text"])
            assert text[k] > 0
            builds.append(r)
        for (k,part),r in zip(((k,p) for k in keys() for p in PARTS),
                              table(folder / f"warm-{seed}.csv"),strict=True):
            assert (r["cc"],int(r["block"]),r["name"],r["part"],int(r["seed"])) == (*k,part,seed)
            assert 0 < int(r["ns"]) <= int(r["wall"])
            rss &= int(r["kib"])>0
            peak[k] = max(peak[k], int(r["kib"]))
        for row, expected in zip(table(folder / f"pairs-{seed}.csv"),schedule(seed),strict=True):
            assert list(row.values())[:8]==list(map(str,expected))
            _,_,cc,b,part,a,name,order = expected
            ax,bx,aw,bw,ar,br = map(int,list(row.values())[8:])
            assert 0<ax<=aw and 0<bx<=bw and min(ar,br)>=0
            rss &= min(ar,br)>0
            for arm,mem in [(a,ar),(name,br)]:
                peak[cc,b,arm]=max(peak[cc,b,arm],mem)
            groups[cc,b,part,a,name,seed].append((bx/ax,order,ax,bx))
    stats = {k:summarize(v) for k,v in groups.items()}
    cells, controls = [], []
    for k,s in sorted(stats.items()):
        cc,b,part,a,name,seed = k
        if a==name:
            controls.append(s["ratio"])
        stock=stats[cc,b,part,a,"stock",seed]["ratio"]
        cells.append(dict(cc=cc,block=b,part=part,base=a,name=name,seed=seed,
                          **s, to_stock=s["ratio"]/stock, peak=peak[cc,b,name],
                          size=text[cc,b,name]/text[cc,b,"stock"]))
    assert len(controls)==48
    return cells, builds, dict(stable=bool(stable),rss=bool(rss),self=min(controls)>=.95 and max(controls)<=1.05)


def summary(cells, builds):
    for cc in CC:
        for j in (0,3):
            for name in ARMS:
                group=[r for r in cells if r["cc"]==cc and r["name"]==name and r["block"]>=j]
                a=[r["ratio"] for r in group if r["base"]==ARMS[0]]
                b=[r["ratio"] for r in group if r["base"]==ARMS[1]]
                nums=[r for r in builds if r["cc"]==cc and r["name"]==name and int(r["block"])>=j]
                yield dict(cc=cc,from_block=j,name=name,mid=median(a),worst=max(a),
                           second=max(b) if b else "",orders=max(max(r["AB"],r["BA"]) for r in group),
                           to_stock=max(r["to_stock"] for r in group),peak=max(r["peak"] for r in group),
                           size=max(r["size"] for r in group),text=median(int(r["text"]) for r in nums),
                           unit_ms=median(int(r["unit_ns"]) for r in nums)/1e6,
                           emit_ms=median(int(r["emit_ns"]) for r in nums)/1e6)


def decisions(overview, quality):
    result = {}
    for name in ARMS[3:]:
        items = [r for r in overview if r["from_block"]==0 and r["name"]==name]
        half = len(items)==2 and all(r["to_stock"]<=.5 for r in items)
        gates = half and all(max(r["second"],r["worst"])<=1.1 and r["peak"]<=32768 and r["size"]<=1.5
                             for r in items)
        result[name]=dict(half=half,candidate=bool(gates and name!="bridge" and all(quality.values())))
    return result


if __name__=="__main__":
    parser=ArgumentParser()
    parser.add_argument("folder",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    cells, builds, quality=verify(args.folder)
    overview=list(summary(cells,builds))
    args.output.mkdir()
    save_csv(args.output/"cells.csv",cells)
    save_csv(args.output/"overview.csv",overview)
    report=json.dumps(dict(quality=quality,decisions=decisions(overview,quality)),indent=1)
    (args.output/"report.json").write_text(report+"\n")
    print(report)
