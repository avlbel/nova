"""Reconstruct every edit, including invalid attempts, before charging the arms."""
import argparse
import json

from cases import ROOT, TASKS, assignments, digest, draft, read_log, save, stamp
import cost
import judge
import lock
import native
import terminal

GRADES = ROOT/"grades.json"
SCORES = ROOT/"scores.csv"
PREP = ROOT/"prep.csv"


def edited(task,pair,log):
    """The replacement final is always relative to the draft, even after a valid first."""
    attempts = {}
    for entry in log:
        (op,*args),reply = entry["args"],entry["text"]
        if op not in ("first","final") or reply==terminal.DENIED:
            continue
        assert op not in attempts
        if op=="final" and args==["same"]:
            attempts[op] = attempts["first"]
            continue
        try:
            attempts[op] = terminal.patch(task,pair,args[0])
        except ValueError:
            attempts[op] = None
    return attempts


def partition(setup,log):
    offset = 0
    for task in setup["order"]:
        start = offset
        while offset<len(log):
            r = log[offset]
            assert r["task"]==task
            offset += 1
            if r["text"]==terminal.DONE:
                break
        yield task,log[start:offset]
    assert len(log)==offset


def roster(seats,interrupted):
    original = assignments()
    pairs = {original[s]["pair"] for s in interrupted if s in original}
    repeat = {"r"+s[1:] for s,r in original.items() if r["pair"] in pairs}
    assert seats==set(original)|repeat


def evaluate(*,record=False,live=False,san=False):
    lock.verify()
    grades = {} if record else json.loads(GRADES.read_text())
    seen = set()
    rows = []
    programs = {t:[] for t in TASKS}
    files = sorted((ROOT/"sessions").glob("*.jsonl"))
    schedule = assignments(True)
    for file in files:
        seat = file.stem
        setup = schedule[seat]
        pair = setup["pair"]
        history = read_log(file)
        assert history
        for task,log in partition(setup,history):
            changed = edited(task,pair,log)
            row = dict(seat=seat,pair=pair,positions=int(setup["positions"]),task=task,
                       transcript=stamp(log),interrupted=int("final" not in changed),
                       form_errors=sum(s is None for s in changed.values()),program="")
            responses = {}
            for stage in ("first","final"):
                source = changed.get(stage)
                row[stage] = row["applied_"+stage] = 0
                row["source_"+stage] = ""
                if source is None:
                    continue
                key = digest(source)
                if key not in seen:
                    if record or live or san:
                        data = judge.grade(task,source,san)
                        assert terminal.inspect(source)==data["digits"]["decision"]
                        if record:
                            grades[key] = data
                        assert grades[key]==data
                    seen.add(key)
                check = grades[key]
                outcome = check["plain"]
                decision = check["digits"]["decision"]
                assert outcome["status"]==check["status"] and dict(outcome,decision=decision)==check["digits"]
                assert judge.generate(task,source)[1]==decision
                responses[key] = decision
                row[stage] = int(check["status"]=="ok")
                row["applied_"+stage] = int(decision["applied"])
                row["source_"+stage] = key
                if stage=="final" and row[stage]:
                    if source not in programs[task]:
                        programs[task].append(source)
                    row["program"] = programs[task].index(source)
            src = draft(task,pair)
            responses[digest(src)] = judge.generate(task,src)[1]
            for i,r in enumerate(log):
                assert terminal.response(task,setup,log[:i],r["args"],
                    query=lambda s:responses[digest(s)])==r["text"],(seat,task,i)
            row["regression"] = int(row["first"] and not row["final"] and not row["interrupted"])
            rows.append((row,log))
    roster({p.stem for p in files},{row["seat"] for row,_ in rows if row["interrupted"]})
    assert seen==set(grades)
    if record:
        save(GRADES,grades)
        save(native.PROGRAMS,programs)
    else:
        assert programs==json.loads(native.PROGRAMS.read_text())
    return rows


def tally(data,count,record):
    prep = {t:dict(task=t,**cost.prep(t,count)) for t in TASKS}
    rows = [dict(r,**cost.charge(log,prep[r["task"]]["preparation"],count)) for r,log in data]
    for path,table in ((PREP,list(prep.values())),(SCORES,rows)):
        if record:
            native.write(path,table)
        assert native.read(path)==[{k:str(v) for k,v in row.items()} for row in table]
    return rows


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--record",action="store_true")
    p.add_argument("--live",action="store_true")
    p.add_argument("--sanitize",action="store_true")
    p.add_argument("--runtime",action="store_true")
    args = p.parse_args()
    if not __debug__ or args.record and (args.sanitize or args.runtime or args.live):
        p.error("keep assertions, use --record separately")
    import tiktoken
    codec = tiktoken.get_encoding("o200k_base")
    data = evaluate(record=args.record,live=args.live,san=args.sanitize)
    rows = tally(data,lambda s:len(codec.encode_ordinary(s)),args.record)
    cost.report(rows,native.results() if args.runtime else {})
