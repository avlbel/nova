"""Reissue logged actions, independently grading both attempts against the actual target."""
from argparse import ArgumentParser
from functools import lru_cache
import json
from pathlib import Path
from revision import HERE, correct, factors, patch, role, runpacks, schedule, versions
from task_cli import DENIED, position, read_log, response
from seal import JUDGE, serialize, verify


def extract(folder,kit=None,saved=None):
    verify()
    if kit:
        runpacks.native.checked_kit(kit)
    else:
        assert saved is not None
    assert {p.stem for p in folder.glob("*.jsonl")}==set(schedule())

    @lru_cache(maxsize=None)
    def judge(task,i,text):
        result = JUDGE.grade(kit,task,i,text)
        assert JUDGE.grade(kit,task,i,text,True)==result
        return result

    programs = {task:[] for task in "ER"}
    records = []
    for seat,(group,order,form) in schedule().items():
        history = []
        last = 0
        record = None
        for seq,event in enumerate(read_log(folder,seat)):
            phase,k,previous = position(history)
            assert k<2 and last<=event["start"]<event["end"] and event["index"]==seq
            task = order[k]
            i = role(group,task)[0]
            args,reply = event["args"],event["text"]
            last = event["end"]
            def check(text):
                if kit:
                    return JUDGE.single(kit,text)
                result = saved[len(records)]["first"]["grade"]
                if result["status"]=="rejected":
                    assert json.loads(reply)==result["diagnostic"]
                    return reply
                return "0"
            assert response(seat,history,args,check)==reply, (seat,seq)
            history.append(event)
            if reply==DENIED or args[0] not in ("first","final"):
                continue
            assert args[0]==phase
            expr = previous if args==["final","same"] else args[1]
            text = patch(group,task,expr)
            grade = (judge(task,i,text) if kit else saved[len(records)][phase]["grade"])
            idx = None
            if grade["status"]=="ok":
                assert grade["index"]==8938
                package = correct(task)
                package[i] = text
                target = programs[task]
                if package not in target:
                    target.append(package)
                idx = target.index(package)
            attempt = dict(expr=expr,grade=grade,program=idx)
            if phase=="first":
                assert (reply=="0")== (grade["status"]!="rejected")
                stale,shift = factors(group,task)
                record = dict(seat=seat,group=group,order=order,form=form,task=task,
                              library=i,stale=stale,shift=shift,first=attempt)
            else:
                record["final"]=attempt
                records.append(record)
                record = None
        assert position(history)==("card",2,None), seat
    assert len(records)==48
    print(len(records),"edits, packages",{t:len(v) for t,v in programs.items()})
    return records,programs


def replay(kit=None):
    records = json.loads((HERE/"answers.json").read_text())
    actual,programs = extract(HERE/"logs",kit,records)
    assert records==actual and (HERE/"programs.json").read_text()==serialize(programs)
    return records


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--kit",type=Path)
    p.add_argument("--new",type=Path)
    args=p.parse_args()
    if not __debug__ or (args.new and not args.kit):
        p.error("keep assertions, pair --new with --kit")
    if args.new:
        items = extract(HERE/"logs",args.kit.resolve())
        args.new.mkdir()
        for name,obj in zip(("answers","programs"),items,strict=True):
            (args.new/(name+".json")).write_text(serialize(obj))
    else:
        replay(args.kit.resolve() if args.kit else None)
