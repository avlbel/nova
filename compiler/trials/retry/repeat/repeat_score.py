"""Check the frozen binary identities, pilot cutoffs and full paired run."""
from argparse import ArgumentParser
from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest.mock import patch

from meter import (HERE, OLD, COUNT, COMPILE, SEEDS, PILOT, b, tail, score,
                   binaries, preliminary, schedule)


def load(path):
    return json.loads(path.read_text())


def archived(stamps):
    # The separate experiment used only revisions 0 and 5, plus six other arms.
    for seed in (29265,29266):
        seen = {}
        for row in b.table(OLD/f"others/builds-{seed}.csv"):
            key = row["task"],row["cc"],int(row["block"]),row["name"]
            assert key not in seen and int(row["seed"])==seed
            seen[key] = row
            if key in stamps:
                assert all(row[field]==stamps[key][field] for field in ("source","object","sha","bytes"))
        assert len(seen)==80
        assert seen.keys() & stamps.keys()=={k for k in stamps if k[2] in (0,5)
                                           and k[3] in (*score.C,"word","bound")}


def pilot_check(pilot,runs,run):
    cost,meta = (load(d/"env.json") for d in (runs,run))
    assert cost["revision"]==meta["revision"]
    at = datetime.fromisoformat(meta["start"])
    assert datetime.fromisoformat(cost["end"])<=at
    rows = []
    for seed,check,record in zip(SEEDS,PILOT,meta["events"],strict=True):
        group,verdict = preliminary(pilot,check)
        before = load(pilot/f"before-{check}.json")
        built,now,last = (datetime.fromisoformat(record[f]) for f in ("built","measured","finished"))
        assert at<built<now<last
        at = last
        assert before==dict(seed=seed,pilot=check,built=record["built"],measured=record["measured"],**verdict)
        assert record==dict(before,finished=record["finished"])
        rows.extend(group)
    assert at<=datetime.fromisoformat(meta["end"])
    return rows,all(not r["controls"] and r["peak"]<=32768 and not r["missing"] for r in meta["events"])


def series(path,seeds,count):
    groups = defaultdict(list)
    for row in b.table(path/"cells.csv"):
        if row["name"]=="bound" or row["name"]==row["base"]:
            k = row["task"],row["cc"],row["part"],row["base"],row["name"],int(row["seed"])
            groups[k].append(row)
    assert len(groups)==80
    for (t,c,p,a,n,s),rows in sorted(groups.items()):
        assert sorted(int(r["block"]) for r in rows)==list(range(6)) and s in seeds
        ratios = [float(r["ratio"]) for r in rows]
        lo,hi = ((.95,1.05) if n==a else (0,1.10 if a in score.C else 1.05))
        yield dict(count=count,seed=s,task=t,cc=c,part=p,base=a,name=n,low=min(ratios),
                   mid=median(ratios),high=max(ratios),outside=sum(not lo<=x<=hi for x in ratios))


def process(folder,out):
    runs,pilot,run = (folder/name for name in ("runs","pilot","timings"))
    assert tail.environment(runs)==tail.environment(run)==tail.environment(OLD/"timings")
    stamps = binaries(run,SEEDS)
    assert stamps==binaries(OLD/"timings",b.SEEDS)
    archived(stamps)
    controls,ok = pilot_check(pilot,runs,run)
    with patch.multiple(tail,COUNT=COUNT,BASE="word"), patch.multiple(
            score.route,ARMS=b.ARMS,NOVA=score.NOVA,DIRECT=score.DIRECT,CANDIDATE="bound",
            PAIRS=score.PAIRS,COMPILE=COMPILE,SEEDS=SEEDS,orders=b.orders,schedule=schedule,
            keys=b.keys,reference=b.reference,prior=b.prior,table=b.table,save_csv=score.save,
            decision=score.decision):
        result = score.route.process(HERE/"checks",runs,run,out)
    b.save_csv(out/"pilot.csv",controls)
    b.save_csv(out/"series.csv",[*series(OLD/"score",b.SEEDS,24),*series(out,SEEDS,COUNT)])
    main = result["overall"]["all_pass"]
    verdict = dict(pilot=ok,main=main,all_pass=ok and main)
    (out/"decision.json").write_text(json.dumps(verdict,sort_keys=True,indent=1)+"\n")
    return verdict


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("--data",type=Path,default=HERE/"data")
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        out = args.out or Path(work)/"recomputed"
        result = process(args.data,out)
        if not args.out:
            snapshot = lambda p:{f.name:f.read_bytes() for f in p.iterdir()}
            assert snapshot(HERE/"score")==snapshot(out)
        print(result)
