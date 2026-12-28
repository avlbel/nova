"""Issue one action. Persist the exact reply, including denials, before returning."""
import fcntl
import json
from pathlib import Path
import sys
import time

START = time.monotonic_ns()

from revision import COMMAND, PROMPT, schedule, versions, card, update, patch, runpacks, seen

DENIED = "команда не принята"
DONE = "записано"


def instruction(name):
    return PROMPT.format(cmd=COMMAND+" "+name)


def position(log):
    phase, index, first = "card",0,None
    for row in log:
        if row["text"]==DENIED:
            continue
        action,*values = row["args"]
        if action=="card":
            phase = "update"
        elif action=="update":
            phase = "first"
        elif action=="first":
            phase,first = "final",values[0]
        elif action=="final":
            phase,index,first = "card",index+1,None
    return phase,index,first


def response(name,log,args,check):
    block,order,form = schedule()[name]
    phase,index,first = position(log)
    if not args or index>=2:
        return DENIED
    task = order[index]
    if phase=="card":
        return card(block,task,form) if args==["card"] else DENIED
    if phase=="update":
        if args[0]!="update" or len(args)!=(2 if form=="seen" else 1):
            return DENIED
        token = args[1] if form=="seen" else None
        if token is not None and not seen.HASH.fullmatch(token):
            return DENIED
        return update(block,task,form,token)
    if args in (["old"],["new"]):
        return versions(block,task)[0 if args==["old"] else 2]
    if len(args)!=2 or args[0]!=phase:
        return DENIED
    expr = first if args==["final","same"] else args[1]
    try:
        text = patch(block,task,expr)
    except ValueError:
        return DENIED
    return check(text) if phase=="first" else DONE


def read_log(folder,name):
    return [json.loads(v) for v in (folder/(name+".jsonl")).read_text().splitlines()]


def terminal(folder,name,args):
    if name not in schedule():
        raise ValueError("unknown seat")
    with (folder/(name+".jsonl")).open("a") as out:
        fcntl.flock(out,fcntl.LOCK_EX)
        log = read_log(folder,name)
        def check(text):
            return runpacks.kernels.bench.judge.single(folder/"kit",text)
        reply = response(name,log,args,check)
        event = dict(index=len(log),args=args,text=reply,start=START,end=time.monotonic_ns())
        print(json.dumps(event,ensure_ascii=False),file=out,flush=True)
    print(reply)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    terminal(Path(sys.argv[1]).resolve(),sys.argv[2],sys.argv[3:])
