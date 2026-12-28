"""Count only the visible protocol. Every attempted command counts, including rereads."""
from collections import Counter
import shlex
import sys
from assignment import COMMAND, HERE, FORMS, reader, schedule
from play import DENIED, instruction, read_log
from speed import results
from submissions import replay


def price(name):
    tokens = reader.tokens
    log = read_log(HERE/"logs", name)
    cost = Counter(intro=tokens(instruction(name)),done=tokens("готово"),
                   elapsed_ns=log[-1]["end"]-log[0]["start"])
    for row in log:
        args = row["args"]
        action = args[0] if args else ""
        cost["calls"] += 1
        cost["server_ns"] += row["end"]-row["start"]
        cost["denied"] += row["text"]==DENIED
        cost["rereads"] += action in ("old","new")
        cost["commands"] += tokens(shlex.join([*COMMAND.split(),name,*args]))
        category = {"card":"card","old":"more","new":"more"}.get(action,"reply")
        cost[category] += tokens(row["text"]+"\n")
    cost["input"] = sum(cost[k] for k in ("intro","card","more","reply"))
    cost["output"] = cost["commands"]+cost["done"]
    cost["tokens"] = cost["input"]+cost["output"]
    return cost


def summarize(answers, scores):
    rows = {s:price(s) for s in schedule()}
    for record in answers:
        cost = rows[record["seat"]]
        for phase in ("first","final"):
            attempt = record[phase]
            status = attempt["grade"]["status"]
            cost[phase+"_"+status] += 1
            if status == "ok":
                gates = scores[record["task"],attempt["program"]]
                for gate,(ratio,peak) in zip(("base","all"),gates,strict=True):
                    cost[phase+"_"+gate] += ratio <= 1.10 and peak <= 32768
        cost["changed"] += record["first"]["expr"]!=record["final"]["expr"]
    return rows


def compare(rows, gate):
    eligible = set(FORMS)
    for subset in ("all","ER","RE",0,1,2,3):
        data = {}
        for form in FORMS:
            keep = [rows[name] for name,(block,order,mode) in schedule().items()
                    if mode==form and (subset in ("all",order) or
                                       (isinstance(subset,int) and block!=subset))]
            total = sum(keep,Counter())
            count = total["final_"+gate]
            unit = total["tokens"]/count if count else None
            data[form] = (count,unit)
            if subset=="all":
                print(form,dict(total))
        print(gate,subset,data)
        for a,(count,unit) in data.items():
            if any(count<n or unit is None or value is None or unit>.95*value
                   for b,(n,value) in data.items() if b!=a):
                eligible.discard(a)
    return sorted(eligible)


if __name__=="__main__":
    if not __debug__:
        sys.exit("keep assertions")
    rows = summarize(replay(),results())
    for name,row in rows.items():
        print(name,*schedule()[name],dict(row))
    for gate in ("base","all"):
        print(gate,"eligible",compare(rows,gate))
