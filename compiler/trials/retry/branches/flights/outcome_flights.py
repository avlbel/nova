"""Reissue agent scores, exact randomized comparisons and sensitivity tables."""
from argparse import ArgumentParser
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from measure import CC, MANUAL, SEEDS, cells
from regroup import regroup
from audit import checked
from experiment import HERE, MODES
from oracle import PARTS, digest
from records import save_csv, table

THRESHOLDS = (1.10, 1.25, 1.50)


def counted(actions, edits, ok):
    rows = []
    for a in actions:
        key,mode = a["seat"],a["mode"]
        series = [r for r in edits if r["seat"] == key]
        assert a["edits"] == len(series) and a["errors"] == sum(not r["accepted"] for r in series)
        initial = [r for r in series if r["phase"] == "first"]
        final = [r for r in series if r["phase"] == "final"]

        def accepted(r, arm=mode):
            return int(bool(r and r[arm] == "ok" and ok.get(r["sha"])))

        first = initial[0] if initial else None
        written = bool(a["commit"])
        assert written == bool(final and final[-1]["accepted"])
        if written:
            assert a["commit"] == final[-1]["sha"] and a["stale"] == 1
        failures = [i for i,r in enumerate(series) if r[mode].startswith("E_SYNTAX")]
        recovery = ""
        if failures:
            i = failures[0]+1
            recovery = accepted(series[i] if i<len(series) else None)
        rows.append(dict(**a, tokens=a["input"]+a["output"], first=accepted(first),
                         chain=int(bool(first and first["chain"])),
                         update=accepted(final[0] if final else None), recovery=recovery,
                         correct=int(written and a["complete"] and ok.get(a["commit"],False)),
                         fixed_base=accepted(first,"base"), fixed_elseif=accepted(first,"elseif")))
    return rows


def performance(rows, units, timing):
    expected = {r["seat"]:digest(units[r["commit"]][1].encode()) for r in rows if r["correct"]}
    meta = json.loads((timing/"env.json").read_text())
    truth = json.loads((HERE/"native/fingerprints.json").read_text())
    assert meta["affinity"] == [0] and meta["inputs"] == {
        p:{k:truth[p][k] for k in ("input","expected")} for p in PARTS}
    for seed in SEEDS:
        builds = table(timing/f"builds-{seed}.csv")
        for cc in CC:
            sources = {r["name"]:r["source"] for r in builds if r["cc"]==cc}
            for base in MANUAL:
                assert sources.pop(base) == digest((HERE/(base+".c")).read_bytes())
            assert sources == expected
    groups, raw, quality = cells(timing)
    for name,data in (("summary",raw),("groups",groups)):
        assert table(timing/(name+".csv")) == [{k:str(v) for k,v in row.items()} for row in data]
    assert quality["builds"] and quality["rss"]
    assign(rows, raw)
    return quality


def assign(rows, raw):
    measurements = {(r["cc"],r["name"],r["base"]):r for r in raw}
    for r in rows:
        seat = r["seat"]
        for view,compilers,bases in (("branches",CC,MANUAL[:1]),("both",CC,MANUAL),
                                    ("gcc",("gcc",),MANUAL),("clang",("clang",),MANUAL)):
            tests = [measurements[cc,seat,b] for cc in compilers for b in bases] if r["correct"] else []
            worst = max((x["worst"] for x in tests), default=None)
            peak = max((x["peak"] for x in tests), default=None)
            r[view+"_worst"] = worst
            r[view+"_peak"] = peak
            for limit in THRESHOLDS:
                r[view+f"_{limit:.2f}"] = int(bool(tests) and peak<=32768 and worst<=limit)


def subset(rows, timing, skip):
    kept = [dict(r) for r in rows if r["triad"] not in skip]
    seats = {r["seat"] for r in kept if r["correct"]}
    if seats:
        _, raw, quality = regroup(timing, only=seats)
        assert quality["builds"] and quality["rss"]
        assign(kept, raw)
    return kept


def ratio(a,b):
    return a/b if b else None


def aggregate(rows, *, extra=True):
    counts = {k:sum(r[k] for r in rows)
              for k in ("tokens","extra","input","output","actions","edits","again","errors",
                        "error_tokens","denied","stale","complete","chain","first","fixed_base",
                        "fixed_elseif","update","correct")}
    spent = counts["tokens"] - (0 if extra else counts["extra"])
    recovered = [r["recovery"] for r in rows if r["recovery"] != ""]
    counts.update(n=len(rows), syntax=len(recovered), fixed=sum(recovered),
                  recovery=ratio(sum(recovered),len(recovered)), charged=spent,
                  distinct=len({r["commit"] for r in rows if r["correct"]}),
                  wall_ms=median(r["interval_ns"] for r in rows)/1e6,
                  terminal_ms=median(r["desk_ns"] for r in rows)/1e6)
    for name in sorted(k for k in rows[0] if k.endswith(("_1.10","_1.25","_1.50"))):
        counts[name] = sum(r[name] for r in rows)
        counts["cost_"+name] = ratio(spent,counts[name])
    counts["cost_correct"] = ratio(spent,counts["correct"])
    return counts


def exact(diffs):
    """Two-sided randomization, exact multiplicity including zero differences."""
    frequencies = Counter({0:1})
    for d in diffs:
        pairs = Counter()
        for value,n in frequencies.items():
            pairs[value+d] += n
            pairs[value-d] += n
        frequencies = pairs
    assert sum(frequencies.values())==1<<len(diffs)
    return sum(n for k,n in frequencies.items() if abs(k)>=abs(sum(diffs)))


def adjust(data):
    ordered = sorted(data,key=lambda r:r["p"])
    last = 0.
    for i,r in enumerate(ordered):
        last = r["holm"] = min(1.,max(last,r["p"]*(len(ordered)-i)))


def comparisons(rows):
    by_key = {(r["triad"],r["mode"]):r for r in rows}
    keys = sorted({t for t,m in by_key})
    assert len(by_key)==len(rows)==len(keys)*3
    for metric in ("tokens","first"):
        data = []
        for a,b in combinations(MODES,2):
            diffs = [by_key[t,b][metric]-by_key[t,a][metric] for t in keys]
            numerator = exact(diffs)
            data.append(dict(metric=metric,a=a,b=b,n=len(keys),delta=sum(diffs),
                             numerator=numerator,p=numerator/(1<<len(keys))))
        adjust(data)
        yield from data


def summaries(rows, unsafe, timing):
    result = []
    drop = {r["triad"] for r in rows if r["seat"] in unsafe}
    for view,skip,extras in (("all",set(),True),("no_extra",set(),False),
                             ("intact",drop,True),("intact_no_extra",drop,False)):
        for mode in MODES:
            group = [r for r in rows if r["mode"]==mode and r["triad"] not in skip]
            result.append(dict(view=view,mode=mode,**aggregate(group,extra=extras)))
    if drop and any(r["triad"] not in drop for r in rows):
        kept = subset(rows, timing, drop)
        for mode in MODES:
            group = [r for r in kept if r["mode"]==mode]
            result.append(dict(view="regrouped",mode=mode,**aggregate(group)))
    return result


def stability(rows, timing):
    for drop in (None,*sorted(set(r["triad"] for r in rows))):
        kept = rows if drop is None else subset(rows, timing, {drop})
        d = {mode:aggregate([r for r in kept if r["mode"]==mode]) for mode in MODES}
        for a,b in combinations(MODES,2):
            for key in ("correct","branches_1.10","both_1.10"):
                x,y = d[a]["cost_"+key],d[b]["cost_"+key]
                yield dict(drop="none" if drop is None else drop,metric=key,a=a,b=b,
                           cost_a=x,cost_b=y,saving=1-y/x if x and y else None)


def calculate(timing):
    live, checks = HERE/"live", HERE/"checks"
    actions, attempts, units, passed = checked(live,checks)
    exclusions = json.loads((checks/"review.json").read_text())
    assert set(exclusions) <= set(units) and all(exclusions.values())
    unsafe = json.loads((live/"disclosures.json").read_text())
    assert set(unsafe) <= {r["seat"] for r in actions}
    for key in exclusions:
        passed[key] = False
    rows = counted(actions,attempts,passed)
    for r in rows:
        r["other_commands"] = unsafe.get(r["seat"],0)
    quality = performance(rows, units, timing)
    data = {"participants":rows,"totals":summaries(rows, unsafe, timing),
            "exact":list(comparisons(rows)), "stability":list(stability(rows, timing))}
    return data, quality


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("timing", type=Path)
    p.add_argument("--out",type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    tables, control = calculate(args.timing)
    with TemporaryDirectory() as work:
        out = args.out or Path(work)/"score"
        out.mkdir()
        for key,rows in tables.items():
            path = out/(key+".csv")
            save_csv(path,rows)
            if not args.out:
                assert path.read_bytes() == (HERE/"score"/path.name).read_bytes()
    print(json.dumps(control,sort_keys=True))
