"""Charge the visible traffic to all assigned tasks before dividing by wins."""
from collections import Counter
from fractions import Fraction
from statistics import median

import contract
from cases import TASKS
import terminal
from lock import requirements

LIMITS = (1.10,1.25,2.00)


def exchanges(log,count):
    end = 0
    for r in log:
        assert end<=r["start_ns"]<=r["end_ns"]
        end = r["end_ns"]
        yield count(" ".join(r["args"])),count(r["text"]),r["end_ns"]-r["start_ns"]


def prep(task,count):
    log = requirements(task)
    tx,rx,service = map(sum,zip(*exchanges(log,count)))
    return dict(commands=len(log),sent=tx,received=rx,preparation=tx+rx,service_ns=service,
                elapsed_ns=log[-1]["end_ns"]-log[0]["end_ns"])


def charge(log,preparation,count):
    out = dict(commands=len(log),denied=0,submissions=0,finds=0,reads=0,lines=0,repeat_lines=0,
               card_tokens=0,find_tokens=0,read_tokens=0,first_tokens=0,final_tokens=0,
               denied_tokens=0,position_tokens=0,resent=0,first_commands="",first_charged="",
               preparation=preparation,sent=0,received=0,service_ns=0,elapsed_ns="")
    seen = set()
    for i,(r,(tx,rx,ns)) in enumerate(zip(log,exchanges(log,count),strict=True)):
        out["sent"]+=tx
        out["received"]+=rx
        out["service_ns"]+=ns
        op,*args = r["args"]
        if r["text"]==terminal.DENIED:
            op = "denied"
            out["denied"]+=1
        out[op+"_tokens"]+=tx+rx
        if op=="card":
            started = r["end_ns"]
        if op in ("read","find"):
            out[op+"s"]+=1
            if r["text"]!="нет строк":
                for line in r["text"].splitlines():
                    key = line.split(" ",1)[0]
                    assert key.isdecimal()
                    out["lines"]+=1
                    out["repeat_lines"]+=int(key in seen)
                    seen.add(key)
        if op in ("first","final"):
            out["submissions"]+=1
        if op=="first":
            out["first_commands"]=i+1
            out["first_charged"]=preparation+out["sent"]+out["received"]
        if op=="final":
            assert i==len(log)-1 and r["text"]==contract.DONE
            out["resent"]=int(args!=["same"])
            out["elapsed_ns"]=r["end_ns"]-started
        if op=="card" or op=="first" and not r["text"].startswith(terminal.ERROR):
            import json
            prefix,sep,diagnostic = r["text"].rpartition("\n")
            data = json.loads(diagnostic)
            if "operands" in data and isinstance(data["operands"][0],list):
                reduced = prefix+sep+terminal.view(data,False)
                out["position_tokens"]+=rx-count(reduced)
    out["total"]=out["sent"]+out["received"]
    out["charged"]=out["total"]+preparation
    assert out["total"]==sum(out[k+"_tokens"] for k in ("card","first","final","read","find","denied"))
    return out


def accepted(row,mode,limit,runtime):
    if not row["final"]:
        return False
    if mode=="correct":
        return True
    ratio,peak = runtime[mode,row["task"],row["program"]]
    return ratio<=limit and peak<=32768


def arm(data,flag,mode="correct",limit=None,runtime=None):
    counts = Counter(r["task"] for r in data)
    side = [r for r in data if r["positions"]==flag]
    wins = sum(accepted(r,mode,limit,runtime) for r in side)
    ans = dict(n=len(side),wins=wins,price=None,raw=None,shared=None)
    for k in ("first","final","charged","total"):
        ans[k]=sum(r[k] for r in side)
    if wins:
        shared = sum(Fraction(r["preparation"],counts[r["task"]]) for r in side)
        ans.update(price=Fraction(ans["charged"],wins),raw=Fraction(ans["total"],wins),
                   shared=(ans["total"]+shared)/wins)
    return ans


def compare(a,b):
    if not a["wins"] or not b["wins"]:
        return None,"n/a"
    saving = 1-b["price"]/a["price"]
    good = saving>=Fraction(1,20) and all(b[k]>=a[k] for k in ("first","final","wins"))
    return saving,"yes" if good else "no"


def fmt(value,scale=1):
    return "n/a" if value is None else f"{float(value*scale):.2f}"


def report(rows,runtime):
    fields = ("first","final","applied_first","applied_final","regression","interrupted",
              "form_errors","commands","denied","reads","finds","lines","repeat_lines",
              "submissions","resent","sent","received","preparation","total","charged",
              "position_tokens","card_tokens","read_tokens","find_tokens","first_tokens",
              "final_tokens","denied_tokens","first_charged")
    print("task positions n", *fields)
    for label in (*TASKS,TASKS):
        for flag in (0,1):
            side = [r for r in rows if r["task"] in label and r["positions"]==flag]
            print(label,flag,len(side),*(sum(r[k] for r in side if r[k]!="") for k in fields))
    for flag in (0,1):
        for k in ("elapsed_ns","service_ns","commands","first_charged","charged"):
            values = [r[k] for r in rows if r["positions"]==flag and r[k]!=""]
            print("median",flag,k,len(values),fmt(median(values) if values else None))
    print("pair charged0 charged1 positions_win")
    pairs = sorted(set(r["pair"] for r in rows))
    for p in pairs:
        a,b = [sum(r["charged"] for r in rows if r["pair"]==p and r["positions"]==f) for f in (0,1)]
        print(p,a,b,int(b<a))
    print("mode limit task omit_pair first0 first1 final0 final1 wins0 wins1",
          "price0 price1 raw0 raw1 shared0 shared1 saving_pct reaches_5pct_with_counts")
    cuts = [(label,"-",[r for r in rows if r["task"] in label]) for label in (*TASKS,TASKS)]
    cuts += [(TASKS,p,[r for r in rows if r["pair"]!=p]) for p in pairs]
    paths = [("correct",None)]
    if runtime:
        paths += [(mode,bound) for mode in ("digits","opt") for bound in LIMITS]
    for mode,bound in paths:
        for label,omitted,data in cuts:
            sides = [arm(data,f,mode,bound,runtime) for f in (0,1)]
            saving,result = compare(*sides)
            print(mode,fmt(bound),label,omitted,*(s[k] for k in ("first","final","wins") for s in sides),
                  *(fmt(s[k]) for k in ("price","raw","shared") for s in sides),fmt(saving,100),result)
