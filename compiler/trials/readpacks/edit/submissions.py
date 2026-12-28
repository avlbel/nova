"""Reconstruct every edit from its command. Trust the stored grades only on offline replay."""
import argparse
from functools import lru_cache
import json
from pathlib import Path
from assignment import HERE, correct, schedule, patch, role, runpacks
from play import DENIED, position, read_log, response
from preflight import JUDGE, serialized, verify


def extract(folder, kit=None, saved=None):
    verify()
    if kit:
        runpacks.native.checked_kit(kit)
    else:
        assert saved is not None

    @lru_cache(maxsize=None)
    def judge(task, i, src):
        grade = JUDGE.grade(kit, task, i, src)
        assert JUDGE.grade(kit, task, i, src, True) == grade
        return grade

    table, programs = [], {t:[] for t in "ER"}
    for seat,(group,order,form) in schedule().items():
        log = read_log(folder, seat)
        history = []
        last = 0
        record = None
        for seq,event in enumerate(log):
            phase, k, previous = position(history)
            assert k < 2 and last <= event["start"] < event["end"]
            last = event["end"]
            assert event["index"] == seq
            task = order[k]
            i = role(group, task)[0]
            args, reply = event["args"], event["text"]
            check = lambda src: JUDGE.single(kit,src) if kit else reply
            assert response(seat,history,args,check) == reply
            history.append(event)
            if reply == DENIED or args[0] not in ("first", "final"):
                continue
            assert args[0] == phase
            expr = previous if args == ["final","same"] else args[1]
            text = patch(group, task, expr)
            grade = (judge(task,i,text) if kit else saved[len(table)][phase]["grade"])
            idx = None
            if grade["status"] == "ok":
                package = correct(task)
                package[i] = text
                target = programs[task]
                if package not in target:
                    target.append(package)
                idx = target.index(package)
            attempt = dict(expr=expr, grade=grade, program=idx)
            if phase == "first":
                assert (reply == "0") == (grade["status"] != "rejected")
                record = dict(seat=seat, group=group, order=order, form=form, task=task,
                              library=i, first=attempt)
            else:
                record["final"] = attempt
                table.append(record)
                record = None
        assert position(history) == ("card", 2, None)
    assert len(table) == 32
    print("verified",len(table),"tasks, distinct packages", {t:len(v) for t,v in programs.items()})
    return table, programs


def replay(kit=None):
    table = json.loads((HERE/"answers.json").read_text())
    actual, programs = extract(HERE/"logs",kit,table)
    assert table == actual
    assert (HERE/"programs.json").read_text() == serialized(programs)
    return table


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kit", type=Path)
    p.add_argument("--new", type=Path)
    args = p.parse_args()
    if not __debug__ or (args.new and not args.kit):
        p.error("keep assertions, pair --new with --kit")
    if args.new:
        items = extract(HERE/"logs",args.kit.resolve())
        args.new.mkdir()
        for name,obj in zip(("answers","programs"),items):
            (args.new/(name+".json")).write_text(serialized(obj))
    else:
        replay(args.kit.resolve() if args.kit else None)
