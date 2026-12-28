"""Price every issued action, including the first read, against the new file in Git."""
import json
from shlex import join
from statistics import median

import ask
from retained_cards import FORMS, HERE, generate, seal, seats
from reader import tokens


def records():
    cards,answers = generate()
    submitted = json.loads((HERE/"answers.json").read_text())
    assert cards.keys()==submitted.keys()==seats().keys()
    assert seal(cards)==json.loads((HERE/"cards.json").read_text())
    assert {p.stem for p in (HERE/"logs").glob("*.jsonl")}==cards.keys()
    for name,(task,changed,form) in seats().items():
        raw = submitted[name]
        reply = json.loads(raw)
        assert isinstance(reply,list) and all(isinstance(s,str) for s in reply)
        correct = answers[task]
        lines = sum(a==b for a,b in zip(reply,correct))
        log = (HERE/"logs"/(name+".jsonl")).read_text().splitlines()
        phase = again = denied = actions = incoming = first = 0
        times = []
        for event in map(json.loads,log):
            args = event["args"]
            msg = ask.step(cards[name],phase,args)
            assert event["ok"]==(msg!=ask.DENIED) and event["ns"]>0
            times.append(event["ns"]/1e6)
            command = ask.command(name)+" "+join(args)
            fee = tokens(command)
            count = tokens(msg+"\n")
            actions+=fee
            incoming+=count
            if phase==0:
                first+=fee+count
            if event["ok"]:
                again+=args==["again"]
                phase+=1
            else:
                denied+=1
        assert phase in (2,3)
        prompt = tokens(ask.instruction(name))
        answer = tokens(raw)
        total = prompt+actions+incoming+answer
        yield dict(file=task, changed=changed, form=form, prompt=prompt, actions=actions,
                   incoming=incoming, answer=answer, total=total, later=total-first-prompt,
                   correct=int(reply==correct), lines=lines, calls=len(log), again=again,
                   denied=denied, times=times)


def show(rows):
    results = {}
    print("base form files lines calls again denied prompt cmd replies final total unit later median_ms")
    for group in ("all","fresh","changed"):
        for form in FORMS:
            part = [r for r in rows if r["form"]==form and
                    (group=="all" or r["changed"]==(group=="changed"))]
            assert len(part)==(4 if group=="all" else 2)
            totals = [sum(r[k] for r in part) for k in
                      ("correct","lines","calls","again","denied","prompt","actions","incoming","answer","total")]
            ok = totals[0]
            unit = totals[-1]/ok if ok else None
            later = sum(r["later"] for r in part)/ok if ok else None
            times = [n for r in part for n in r["times"]]
            print(group,form,*totals,unit,later,round(median(times),4))
            results[group,form] = (ok,unit)
    for group in ("all","fresh","changed"):
        count,seen = results[group,"seen"]
        for base in ("full","diff"):
            reference = results[group,base][1]
            print(group,"seen vs",base,round(100*(1-seen/reference),3) if reference and seen else None)
    success,price = results["all","seen"]
    full = results["all","full"][1]
    print("gate",bool(success==4 and full and price<=0.95*full))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    show(list(records()))
