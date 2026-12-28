"""Re-register the exact commands, evaluate both attempts and charge the full bill."""
import argparse
import json
from pathlib import Path
from unittest.mock import patch as patch_fn

from cases import (ROOT, NAMES, TASKS, BROKEN, assignments, draft, read_log, checked_kit,
                   stamp, save, digest, correct)
from judge import grade, verify, packet
from terminal import DENIED, DONE, batch, single, response, complete, patch
from versus_c.calls.measure import read, write


def sessions():
    for seat, setup in assignments().items():
        log = read_log(ROOT/"sessions"/(seat+".jsonl"))
        used = 0
        for task in setup["order"]:
            portion = [r for r in log if r["task"] == task]
            assert portion == log[used:used+len(portion)]
            used += len(portion)
            assert all(r["start_ns"] <= r["end_ns"] for r in portion)
            assert sum(r["text"]==DONE for r in portion)<=1
            if any(r["text"]==DONE for r in portion):
                assert portion[-1]["text"]==DONE
            else:
                assert used==len(log)
            yield seat, setup, task, portion
        assert used==len(log)


def codes(rows):
    by_stage = {}
    for r in rows:
        stage = r["args"][0]
        if stage in ("first","final") and r["text"]!=DENIED:
            assert stage not in by_stage
            by_stage[stage] = r["args"][1]
    a, b = by_stage.get("first"), by_stage.get("final")
    return a, a if b=="same" else b


def module_pack(task, order, code):
    if code is None:
        return None
    try:
        return complete(patch(task, order, code), task)
    except ValueError:
        return None


def transcript(kit, task, setup, log, replies):
    """The cached answers below are keyed by the exact library bytes."""
    def from_cache(_kit, source):
        return replies[digest(source)]

    def many(_kit, sources):
        return [from_cache(None, s) for s in sources]

    for j, r in enumerate(log):
        args = (kit, task, setup, log[:j], r["args"])
        if kit:
            assert response(*args) == r["text"]
        with patch_fn("terminal.single", from_cache), patch_fn("terminal.batch", many):
            assert response(*args) == r["text"]


def evaluate(kit=None, san=False):
    verify()
    if kit:
        checked_kit(kit)
    saved = {} if kit else json.loads((ROOT/"grades.json").read_text())
    facts, receipts = {}, {}
    programs = {task:[] for task in TASKS}
    rows = []
    for seat, setup, task, log in sessions():
        order = setup["keys"][task]
        raw = codes(log)
        versions = [module_pack(task, order, c) for c in raw]
        original = complete(draft(task), task)
        row = dict(seat=seat, pair=setup["pair"], series=int(setup["series"]), task=task,
                   transcript=stamp(log), program=-1, interrupted=int(not log or log[-1]["text"]!=DONE))
        for stage, texts in zip(("draft","first","final"), (original,*versions)):
            if texts is None:
                row[stage] = row["repaired_"+stage] = 0
                row["new_errors_"+stage] = ""
                row["static_"+stage] = ""
                row["changed_"+stage] = ""
                continue
            keys = [digest(s) for s in texts]
            for i, (key, source) in enumerate(zip(keys,texts)):
                if key not in facts:
                    if kit:
                        result = grade(kit, task, i, source, san)
                        reply = single(kit,source)
                    else:
                        result, reply = saved[key]["result"], saved[key]["reply"]
                    assert result["status"] in ("ok","wrong","trap","rejected")
                    if reply=="0":
                        assert result["status"]!="rejected"
                        if result["status"]=="ok":
                            assert result["index"]==packet(task,i)[1]
                    else:
                        assert result==dict(status="rejected", diagnostic=json.loads(reply))
                    facts[key] = dict(task=task,index=i,reply=reply,result=result)
                    receipts[key] = reply
                assert (facts[key]["task"], facts[key]["index"]) == (task,i)
            if kit:
                assert batch(kit, [texts[i] for i in order]) == [receipts[keys[i]] for i in order]
            ok = {i for i,k in enumerate(keys) if facts[k]["result"]["status"]=="ok"}
            admitted = {i for i,k in enumerate(keys) if receipts[k]=="0"}
            if stage=="draft":
                before, static = ok, admitted
                assert ok==set(range(8))-{i for i,_ in BROKEN[task]}
                assert admitted==ok|{5}
                continue
            row[stage] = int(len(ok)==8)
            row["repaired_"+stage] = len(ok-static)
            row["new_errors_"+stage] = len(before-ok)
            row["static_"+stage] = len(admitted)
            row["changed_"+stage] = sum(a!=b for a,b in zip(texts, original))
            if stage=="final" and row[stage]:
                if texts not in programs[task]:
                    programs[task].append(texts)
                row["program"] = programs[task].index(texts)
        transcript(kit, task, setup, log, receipts)
        rows.append((row, log))
    if not kit:
        assert saved == facts
    return facts, programs, rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--sanitize", action="store_true")
    parser.add_argument("--runtime", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.record or args.sanitize) and not args.kit or args.record and args.sanitize:
        parser.error("keep assertions, use --kit, record separately")
    import tiktoken
    import cost
    encoder = tiktoken.get_encoding("o200k_base")
    def count(s):
        return len(encoder.encode_ordinary(s))
    facts, programs, rows = evaluate(args.kit, args.sanitize)
    if args.record:
        save(ROOT/"grades.json", facts)
        save(ROOT/"programs.json", programs)
    assert json.loads((ROOT/"grades.json").read_text()) == facts
    assert json.loads((ROOT/"programs.json").read_text()) == programs
    print("modules",len(facts),"programs",{m:len(p) for m,p in programs.items()})
    for task in TASKS:
        print("preparation",task,cost.preparation(task, count))
    data = []
    for grade_row, log in rows:
        setup = assignments()[grade_row["seat"]]
        charge = cost.charge(setup, grade_row["task"], log, count, grade_row)
        assert not charge.keys() & grade_row.keys(), charge.keys() & grade_row.keys()
        data.append({**grade_row, **charge})
    if args.record:
        write(ROOT/"scores.csv", data)
    assert read(ROOT/"scores.csv") == [{k:str(v) for k,v in row.items()} for row in data]
    if args.runtime:
        import native
        cost.report(data, native.results())
    else:
        cost.report(data)


if __name__ == "__main__":
    main()
