"""Reproduce the two snapshots, grade and bill every assignment, including failures."""
import argparse
import json
from pathlib import Path
from unittest.mock import patch as override

from common import TASKS, ROOT, digest, stamp, read_log, checked_kit, batch, single, save, DONE
from drafts import assignments, blocks, complete, FAILED
import bench
import charge
import edit
import lock


def submitted(rows):
    codes = {}
    for i, row in enumerate(rows):
        op = edit.phase(rows[:i], row["args"])
        if op in ("first","final"):
            assert op not in codes
            codes[op] = row["args"][1]
    if codes.get("final")=="same":
        codes["final"] = codes["first"]
    return codes


def versions(task, setup, rows):
    yield "draft", complete(task, blocks(task))
    codes = submitted(rows)
    for stage in ("first", "final"):
        try:
            data = edit.patch(task,setup["keys"][task],codes[stage])
        except (ValueError, KeyError):
            yield stage, None
        else:
            yield stage, complete(task, data)


def sessions():
    for seat, setup in assignments().items():
        log = read_log(ROOT/"sessions"/(seat+".jsonl"))
        used = 0
        for task in setup["order"]:
            portion = [r for r in log if r["task"]==task]
            assert portion == log[used:used+len(portion)]
            used += len(portion)
            if not portion or portion[-1]["text"]!=DONE:
                assert used==len(log)
            yield seat, setup, task, portion
        assert used==len(log)


def validate(kit, task, setup, rows, facts):
    def cached(_, texts):
        return [facts[digest(text)]["reply"] for text in texts]
    for i, row in enumerate(rows):
        args = kit, task, setup, rows[:i], row["args"]
        if kit:
            assert edit.response(*args)==row["text"]
        with override("edit.batch", cached):
            assert edit.response(*args)==row["text"]


def evaluate(kit=None, san=False):
    lock.verify(kit)
    saved = {} if kit else json.loads((ROOT/"grades.json").read_text())
    facts, costs = {}, []
    programs = {t:[] for t in TASKS}
    for seat, setup, task, log in sessions():
        order = setup["keys"][task]
        row = dict(seat=seat, pair=setup["pair"], excerpt=int(setup["excerpt"]), task=task,
                   transcript=stamp(log), program=-1)
        for stage, texts in versions(task, setup, log):
            if texts is None:
                row[stage]=0
                row["static_"+stage]=row["wrong_"+stage]=row["new_errors_"+stage]=""
                continue
            keys = [digest(text) for text in texts]
            for i,(text,key) in enumerate(zip(texts,keys,strict=True)):
                if key not in facts:
                    if kit:
                        result = bench.judge.grade(kit,task,i,text,san)
                        reply = single(kit,text)
                    else:
                        result, reply = saved[key]["result"], saved[key]["reply"]
                    if reply=="0":
                        assert result["status"] in ("ok","wrong","trap")
                        if result["status"]=="ok":
                            assert result["index"]==bench.model.packet(task,i)[1]
                    else:
                        assert result==dict(status="rejected", diagnostic=json.loads(reply))
                    facts[key] = dict(task=task,index=i,reply=reply,result=result)
                assert (facts[key]["task"], facts[key]["index"]) == (task,i)
            if kit:
                assert batch(kit,[texts[i] for i in order]) == [facts[keys[i]]["reply"] for i in order]
            ok = {i for i,k in enumerate(keys) if facts[k]["result"]["status"]=="ok"}
            admitted = {i for i,k in enumerate(keys) if facts[k]["reply"]=="0"}
            if stage=="draft":
                before = ok
                assert ok==admitted==set(range(8))-set(FAILED[task])
                continue
            row[stage] = int(len(ok)==8)
            row["static_"+stage] = len(admitted)
            row["wrong_"+stage] = len(admitted-ok)
            row["new_errors_"+stage] = len(before-ok)
            if stage=="final" and row[stage]:
                if texts not in programs[task]:
                    programs[task].append(texts)
                row["program"] = programs[task].index(texts)
        validate(kit,task,setup,log,facts)
        costs.append((row, log))
    return facts, programs, costs


def replay(kit, san, record):
    import tiktoken
    encoder = tiktoken.get_encoding("o200k_base")
    def count(s):
        return len(encoder.encode_ordinary(s))
    facts, programs, costs = evaluate(kit,san)
    if record:
        save(ROOT/"grades.json", facts)
        save(ROOT/"programs.json", programs)
    assert json.loads((ROOT/"grades.json").read_text())==facts
    assert json.loads((ROOT/"programs.json").read_text())==programs
    print("modules",len(facts),"programs",{m:len(p) for m,p in programs.items()})
    for task in TASKS:
        print("preparation",task,charge.preparation(task, count))
    data = []
    for row, log in costs:
        setup = assignments()[row["seat"]]
        price = charge.charge(setup, row["task"], log, count)
        assert not row.keys() & price.keys()
        data.append(row | price)
    scores = ROOT/"scores.csv"
    if record:
        assert not scores.exists()
        bench.native.write(scores, data)
    assert bench.native.read(scores)==[{k:str(v) for k,v in row.items()} for row in data]
    return data


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.record or args.sanitize) and not args.kit or args.record and args.sanitize:
        parser.error("keep assertions, use --kit, record separately")
    if args.kit:
        checked_kit(args.kit)
    replay(args.kit,args.sanitize,args.record)
