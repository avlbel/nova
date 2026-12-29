"""Small synthetic test of the six orders, offline validator and decision thresholds."""
from contextlib import redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cost import (ARMS, COLUMNS, KEYS, FLAGS, LOOP_DIR, SEEDS, check_sources,
                  digest, schedule, sim_expected)
from cost_report import process, table, validate


def reject(controls, runs):
    try:
        validate(controls,runs)
    except (AssertionError, ValueError):
        return
    raise AssertionError("incorrect data accepted")


def check():
    with TemporaryDirectory() as work:
        root=Path(work)
        control, runs, report=(root/k for k in ("control","runs","report"))
        for path in control,runs:
            path.mkdir()
            env=dict(affinity=[0],flags=list(FLAGS),cpu="synthetic",tools={},python="synthetic")
            (path/"environment.json").write_text(json.dumps(env))
        known = check_sources()
        answers={}
        for line in (LOOP_DIR/"checked.jsonl").read_text().splitlines():
            b,t,_,_,_,_,_,replies=json.loads(line)
            answers[t,b]=dict(zip(("probe","short","wide"),replies))
        sim={b:digest(sim_expected(b)) for b in range(6)}
        by_key={}
        with (control/"checked.jsonl").open("x") as f:
            for t,cc,b in KEYS:
                for n in ARMS:
                    key=t,cc,b,n
                    src=known.get(key,digest(str((t,b,n)).encode()))
                    obj=digest(str(key).encode())
                    size=dict(stock=100,owner=160,targeted=150)[n]
                    row=dict(task=t,cc=cc,block=b,arm=n,source=src,object=obj,bytes=1000,text=size,
                             exports=digest(t.encode()),public=26,**answers[t,b],simulate=sim[b])
                    by_key[key]=row
                    print(json.dumps(row),file=f)
        for seed in SEEDS:
            path=runs/f"times-{seed}.csv"
            with path.open("x",newline="") as out:
                w=csv.writer(out,lineterminator="\n")
                w.writerow(COLUMNS)
                for key in schedule(seed):
                    _,_,_,t,cc,b,_,_,n=key
                    r=by_key[t,cc,b,n]
                    ns=dict(stock=1000,owner=3000,targeted=2000)[n]
                    w.writerow([*key,r["source"],r["object"],r["text"],100,ns])
        with redirect_stdout(StringIO()):
            process(control,runs,report)
        assert [len(table(report/(k+".csv"))) for k in ("triples","overview","cells","orders")]==[288,24,96,48]
        groups=json.loads((report/"result.json").read_text())
        assert len(groups)==4
        for g in groups.values():
            assert g["build"] and g["size"] and g["always_lower"]
            assert g["worst_to_owner"]==2/3 and g["worst_to_stock"]==2
        lines=path.read_text().splitlines(True)
        path.write_text("".join(lines[:-1]))
        reject(control,runs)
        lines[1],lines[2]=lines[2],lines[1]
        path.write_text("".join(lines))
        reject(control,runs)
        lines[1],lines[2]=lines[2],lines[1]
        lines[1]=lines[1].replace(lines[1].split(",")[10],"0"*64)
        path.write_text("".join(lines))
        reject(control,runs)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    check()
    print("synthetic: six orders, limits, missing/reordered/different objects OK")
