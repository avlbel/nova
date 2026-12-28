"""Denominators and paired sensitivity. Replay with no writes, including token counts."""
import argparse
from statistics import median

import assess
from common import TASKS
import bench

LIMITS = (1.10, 1.25, 2.00)


def passes(row, runtime, limit, mode):
    if not row["final"]:
        return False
    if limit is None:
        return True
    ratio, peak = runtime[mode,row["task"],row["program"]]
    return ratio <= limit and peak <= 32*1024


def costs(rows, runtime, limit=1.10, mode="b4"):
    n = sum(passes(r,runtime,limit,mode) for r in rows)
    traffic = sum(r["total"] for r in rows)
    prep = sum(r["preparation"] for r in rows)
    per_task = {r["task"]:r["preparation"] for r in rows}
    return n, [(traffic+x)/n if n else None for x in (prep, sum(per_task.values())/2, 0)]


def compare(rows, runtime, limit=1.10, mode="b4"):
    groups = [[r for r in rows if r["excerpt"]==i] for i in (0,1)]
    assert all(len(g)==len(rows)/2 for g in groups)
    (n,a),(m,b) = [costs(g,runtime,limit,mode) for g in groups]
    rounded = lambda xs:[round(x,3) if x is not None else "NA" for x in xs]
    print(mode,limit,n,m,rounded(a),rounded(b),
          rounded([100*(1-y/x) for x,y in zip(a,b)]) if m and n else "NA")


def show(rows, runtime):
    keys = ("first","final","static_first","static_final","wrong_first","wrong_final",
            "new_errors_first","new_errors_final","read_commands","read_files","repeat_files",
            "commands","submissions","changed_patch","form_errors","denied","interrupted",
            "sent","received","preparation","total","charged","card_tokens","read_tokens",
            "first_tokens","final_tokens")
    for flag in (0,1):
        group = [r for r in rows if r["excerpt"]==flag]
        print(flag, {k:sum(r[k] or 0 for r in group) for k in keys})
        for name in ("elapsed_ns","service_ns"):
            observed = [r[name]/1e9 for r in group if r[name]!=""]
            print(name, len(observed), "median,s", round(median(observed),5) if observed else "NA")
    print("charged, half of preparation once, traffic alone. Savings in percent.")
    compare(rows,runtime,None)
    if runtime:
        for mode in ("b4","nova"):
            for limit in LIMITS:
                compare(rows,runtime,limit,mode)
    for task in TASKS:
        print(task, end=" ")
        compare([r for r in rows if r["task"]==task],runtime,1.10 if runtime else None)
    for pair in range(6):
        print("omit",pair,end=" ")
        compare([r for r in rows if r["pair"]!=pair],runtime,1.10 if runtime else None)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime",action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    rows = assess.replay(None,False,False)
    show(rows,bench.results() if args.runtime else {})
