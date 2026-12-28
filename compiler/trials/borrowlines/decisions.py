"""Audit where each participant placed state reads relative to the nested call."""
from collections import Counter

from common import ROOT, TASKS
import assess
from drafts import FAILED, state
from edit import tokens, patch


def check():
    prices = {}
    counts = Counter()
    for seat,setup,task,log in assess.sessions():
        codes = assess.submitted(log)
        assert len(codes)==2
        for stage,code in codes.items():
            blocks = patch(task,setup["keys"][task],code)
            family = set()
            for i in FAILED[task]:
                rows = blocks[i]
                history = [tokens(s) for s in rows]
                # Array in &mut is not a read. Locate each direct use of state[0].
                reads, steps, mixes = [], [], []
                for j,parts in enumerate(history):
                    for k,word in enumerate(parts):
                        if word==state(task,i) and parts[k+1:k+4]==["[","0","]"]:
                            reads.append((j,k))
                        if word=="step"+str(i):
                            steps.append((j,k))
                        if word=="mix"+str(i):
                            mixes.append((j,k))
                step, = steps
                mix, = mixes
                assert step[0]<len(rows)-1 and len(reads)>=2
                assert min(reads)<step<max(reads)
                assert reads[-1][0]>step[0] or reads[-1][1]>step[1]
                kind = "mix" if mix[0]==step[0] else "step"
                family.add((kind,len(reads)))
                counts[stage, task, "repairs"] += 1
            shape, = family
            counts[stage,task,*shape] += 1
            prices[seat,task,stage] = shape
    print(dict(sorted(counts.items())))
    print("changed", [(s,t) for s,t,m in prices if m=="first"
                      and prices[s,t,m]!=prices[s,t,"final"]])


def binaries():
    rows = [assess.bench.native.read(ROOT/f/"builds.csv") for f in ("first","repeat")]
    for mode in ("b4","nova"):
        for t in TASKS:
            hashes = [{r["name"]:r["binary"] for r in run if (r["mode"],r["task"])==(mode,t)}
                      for run in rows]
            a,b = hashes
            print(mode, t, len(a), "distinct", len(set(a.values())), len(set(b.values())),
                  "same", sum(a[k]==b[k] for k in a))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    check()
    binaries()
