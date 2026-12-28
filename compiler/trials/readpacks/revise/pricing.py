"""Price the complete protocol and report the change from first to final submission."""
from collections import Counter
from hashlib import sha256
import shlex
import sys
from revision import BLOCKS, COMMAND, FORMS, HERE, reader, schedule, versions
from task_cli import DENIED, instruction, read_log, position
from replay import replay
from measure import results


def expenses(seat):
    tokens = reader.tokens
    log = read_log(HERE/"logs",seat)
    counts = Counter(intro=tokens(instruction(seat)),done=tokens("готово"),
                     elapsed_ns=log[-1]["end"]-log[0]["start"])
    block,order,form = schedule()[seat]
    actions = {t:Counter() for t in order}
    for n,event in enumerate(log):
        _,k,_ = position(log[:n])
        row = actions[order[k]]
        args = event["args"]
        action = args[0] if args else ""
        row["calls"]+=1
        row["server_ns"]+=event["end"]-event["start"]
        row["commands"]+=tokens(shlex.join([*COMMAND.split(),seat,*args]))
        row["denied"]+=event["text"]==DENIED
        row["old"]+=action=="old" and event["text"]!=DENIED
        row["new"]+=action=="new" and event["text"]!=DENIED
        if action=="update" and form=="seen" and event["text"]!=DENIED:
            a = versions(block,order[k])[0]
            row["matched"]+=args[1]==sha256(a.encode()).hexdigest()
        category = {"card":"card","update":"update","old":"more","new":"more"}.get(action,"reply")
        row[category]+=tokens(event["text"]+"\n")
    for item in actions.values():
        counts.update(item)
    counts["input"]=sum(counts[k] for k in ("intro","card","update","more","reply"))
    counts["output"]=counts["commands"]+counts["done"]
    counts["tokens"]=counts["input"]+counts["output"]
    return counts,actions


def units(row,scores):
    ans = Counter()
    for phase in ("first","final"):
        a = row[phase]
        status = a["grade"]["status"]
        ans[phase+"_"+status]+=1
        if status=="ok" and scores is not None:
            for gate,(speed,peak) in zip(("base","all"),scores[row["task"],a["program"]],strict=True):
                ans[phase+"_"+gate]+=speed<=1.10 and peak<=32768
    ans["corrected"]+=ans["final_ok"]>ans["first_ok"]
    ans["regressed"]+=ans["first_ok"]>ans["final_ok"]
    ans["edited"]+=row["first"]["expr"]!=row["final"]["expr"]
    return ans


def compare(rows,gate):
    eligible = set(FORMS)
    for subset in ("all","ER","RE",*BLOCKS):
        data = {}
        for form in FORMS:
            keep = [rows[name] for name,(block,order,mode) in schedule().items()
                    if mode==form and (subset in ("all",order) or
                                       (isinstance(subset,int) and block!=subset))]
            total = sum(keep,Counter())
            count = total["final_"+gate]
            data[form] = count,total["tokens"]/count if count else None
        print(gate,subset,data)
        for a,(count,unit) in data.items():
            if any(count<n or unit is None or value is None or unit>.95*value
                   for b,(n,value) in data.items() if b!=a):
                eligible.discard(a)
    return sorted(eligible)


def report(records,scores):
    fees = {seat:expenses(seat) for seat in schedule()}
    rows = {k:v[0] for k,v in fees.items()}
    factors = Counter()
    for r in records:
        name = r["seat"]
        data = units(r,scores)
        rows[name].update(data)
        key = r["form"],r["stale"],r["shift"]
        actions = fees[name][1][r["task"]]
        for col in ("first_ok","final_ok","final_wrong","final_rejected","edited","final_base","final_all"):
            factors[key,col]+=data[col]
        factors[key,"reads"]+=actions["new"]
        factors[key,"ask"]+=actions["new"]>0
    for name,row in rows.items():
        print(name,*schedule()[name],dict(row))
    for mode in FORMS:
        print(mode,dict(sum((rows[s] for s,(_,_,f) in schedule().items() if f==mode),Counter())))
        for stale in range(2):
            for shift in range(2):
                k = mode,stale,shift
                print(k,{col:n for (key,col),n in factors.items() if key==k})
    for gate in (("ok",) if scores is None else ("ok","base","all")):
        print(gate,"eligible",compare(rows,gate))


if __name__=="__main__":
    if not __debug__ or sys.argv[1:] not in ([],["--semantic"]):
        raise SystemExit("keep assertions, use --semantic for correctness only")
    report(replay(),None if len(sys.argv)>1 else results())
