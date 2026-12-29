"""Recompute paired order statistics and the per-revision admission decisions."""
from collections import defaultdict
from statistics import median, quantiles

from forge import BASE
from wq_measure import PARTS, ROUNDS, SEEDS, schedule, variants
from records import table


def summarize(samples):
    ratios = [r[1]/r[0] for r in samples]
    ab, ba = [[r[1]/r[0] for r in samples if r[-1] == order] for order in ("AB", "BA")]
    assert len(samples)%ROUNDS == 0 and len(ab) == len(ba) == len(samples)//2
    low, middle, high = quantiles(ratios, method="inclusive")
    return dict(pairs=len(samples), q25=low, ratio=middle, q75=high, ab=median(ab), ba=median(ba),
                a_ns=median(r[0] for r in samples), b_ns=median(r[1] for r in samples),
                process=median(r[3]/r[2] for r in samples), peak=max(r[5] for r in samples))


def check_builds(folder, accepted):
    keys = list(variants(accepted))
    builds, peak = {}, defaultdict(int)
    valid = True
    for seed in SEEDS:
        rows = table(folder / f"builds-{seed}.csv")
        for r, (key, src) in zip(rows, keys, strict=True):
            task, b, name = key
            assert (r["task"], int(r["block"]), r["name"]) == key and int(r["seed"]) == seed
            assert int(r["bytes"]) > 0 and len(r["sha"]) == 64
            assert r["source"] == ("" if src is None else next(s for t, i, s in accepted
                                                               if (t,i) == (task,b) and accepted[t,i,s] == src))
            assert int(r["build_ns"]) == sum(int(r[f+"_ns"]) for f in ("emit", "unit", "driver", "link"))
            if key in builds:
                valid &= builds[key] == r["sha"]
            builds[key] = r["sha"]
        warms = table(folder / f"warm-{seed}.csv")
        for r, (key, p) in zip(warms, ((k, p) for k,_ in keys for p in PARTS), strict=True):
            assert (r["task"], int(r["block"]), r["name"]) == key and int(r["seed"]) == seed
            assert r["part"] == p and 0 < int(r["ns"]) <= int(r["wall"])
            valid &= int(r["kib"]) > 0
            peak[key] = max(peak[key], int(r["kib"]))
    return builds, peak, bool(valid)


def cells(folder, accepted):
    builds, peak, stable = check_builds(folder, accepted)
    valid_rss = True
    groups, results = defaultdict(list), []
    for seed in SEEDS:
        rows = table(folder / f"pairs-{seed}.csv")
        for r, expected in zip(rows, schedule(builds, seed), strict=True):
            assert list(r.values())[:8] == list(map(str, expected))
            _, _, task, b, part, a, name, order = expected
            values = tuple(map(int, list(r.values())[8:]))
            ax, bx, aw, bw, ar, br = values
            assert 0 < ax <= aw and 0 < bx <= bw and min(ar,br) >= 0
            valid_rss &= min(ar,br) > 0
            for key, rss in [((task,b,a),ar), ((task,b,name),br)]:
                peak[key] = max(peak[key], rss)
            kind = builds[task,b,name] if name.startswith("n") else name
            groups[task,b,kind,a,seed,part].append((*values,order))
    indexed = defaultdict(dict)
    controls = []
    for (task, b, kind, a, seed, part), samples in sorted(groups.items()):
        s = summarize(samples)
        names = [name for (t,i,name), elf in builds.items() if (t,i) == (task,b)
                 and (elf if name.startswith("n") else name) == kind]
        assert len(names)*ROUNDS == len(samples)
        results.append(dict(task=task, block=b, names="+".join(names), base=a, seed=seed, part=part, **s))
        if a == kind:
            controls.append(s["ratio"])
        for name in names:
            indexed[task,b,name,a][seed,part] = s
    assert len(controls) == len(BASE)*6*len(PARTS)*len(SEEDS)
    # An ELF group also shares its worst RSS observation, including warm-ups.
    shared = defaultdict(int)
    for (task, b, name), elf in builds.items():
        if name.startswith("n"):
            shared[task,b,elf] = max(shared[task,b,elf], peak[task,b,name])
    rows = []
    for k in builds:
        task, b, name = k
        if name.startswith("n"):
            peak[k] = shared[task,b,builds[k]]
        for a in BASE[task] if name.startswith("n") else BASE[task][:1]:
            stats = indexed[task,b,name,a]
            assert len(stats) == 4
            rows.append(dict(task=task, block=b, name=name, base=a, peak=peak[k],
                             worst=max(x["ratio"] for x in stats.values()),
                             orders=max(max(x["ab"],x["ba"]) for x in stats.values())))
    quality = dict(builds_and_warm=stable, rss=bool(valid_rss),
                   self=min(controls) >= .95 and max(controls) <= 1.05)
    return results, rows, quality
