"""Audit the recorded sessions, charge every terminal exchange, select the exact finals."""
import argparse
import json
from pathlib import Path
from statistics import median

from cases import ROOT, TASKS, assignments, digest, read_log
from judge import judge, model_digest, expected, program, save, sealed, verify_kit
from terminal import DENIED, stage, response
from versus_c.calls.measure import read, write


def cost(log, count):
    sent = sum(count(" ".join(row["args"])) for row in log)
    got = sum(count(row["text"]) for row in log)
    assert all(0 < row["start_ns"] <= row["end_ns"] for row in log)
    assert all(a["end_ns"] <= b["start_ns"] for a,b in zip(log,log[1:]))
    return dict(sent=sent, received=got, total=sent+got, commands=len(log),
                elapsed_ns=log[-1]["end_ns"]-log[0]["end_ns"],
                service_ns=sum(r["end_ns"]-r["start_ns"] for r in log))


def sessions(live=False):
    for seat, setup in assignments().items():
        log = read_log(ROOT / "sessions" / (seat+".jsonl"))
        remaining = list(log)
        for task in setup["order"]:
            rows, answers = [], {}
            while remaining:
                row = remaining.pop(0)
                assert row["task"] == task
                args = row["args"]
                op = stage(rows, args)
                if live or op != "first":
                    assert response(task, setup["focus"], rows, args) == row["text"], (seat, task, args)
                if op in ("first", "final"):
                    assert op not in answers and row["text"] != DENIED
                    answers[op] = args[1]
                rows.append(row)
                if op == "final":
                    break
            assert list(answers) == ["first","final"]
            if answers["final"] == "same":
                answers["final"] = answers["first"]
            yield seat, setup, task, rows, answers
        assert not remaining


def grades(kit):
    unique, output = {}, {}
    for seat, _, m, _, answers in sessions(live=True):
        for op, code in answers.items():
            name = seat+"-"+m+"-"+op
            if (m, code) not in unique:
                unique[m,code] = judge(kit,m,code)
            output[name] = unique[m,code]
    print("different answers", len(unique))
    return output


def rows_for(grading):
    import tiktoken
    encoder = tiktoken.get_encoding("o200k_base")
    def count(s):
        return len(encoder.encode_ordinary(s))
    prep = {m:cost(read_log(ROOT / "requests" / (m+".jsonl")), count) for m in TASKS}
    print("preparation", prep)
    for seat, setup, task, rows, answers in sessions():
        prefix = seat+"-"+task+"-"
        counts = cost(rows, count)
        counts.update(seat=seat, pair=setup["pair"], task=task, access=int(setup["focus"]),
                      preparation=prep[task]["total"], charged=counts["total"]+prep[task]["total"],
                      changed=int(answers["first"] != answers["final"]),
                      denied=sum(row["text"] == DENIED for row in rows))
        for op in ("read","focus"):
            queries = [r for r in rows if r["args"][0] == op and r["text"] != DENIED]
            counts[op] = len(queries)
            counts[op+"_names"] = sum(len(r["args"])-1 for r in queries)
        for op, answer in answers.items():
            grade = grading[prefix+op]
            counts[op] = grade["status"]
            if "source" in grade:
                assert grade["source"] == digest(program(task,answer))
            if grade["status"] == "ok":
                assert grade["outcomes"] == model_digest(expected(task)) and not grade["errors"]
        a,b = (set(grading[prefix+op].get("errors",{})) for op in ("first","final"))
        counts.update(fixed_outputs=len(a-b), new_outputs=len(b-a))
        yield counts


def finals():
    grading = json.loads((ROOT / "grades.json").read_text())
    for seat, _, m, _, answers in sessions():
        grade = grading[seat+"-"+m+"-final"]
        if grade["status"] == "ok":
            code = answers["final"]
            assert grade["source"] == digest(program(m,code))
            yield seat, m, code


def summary(rows):
    for label in ("P","W","PW"):
        for feature in (0,1):
            block = [r for r in rows if r["task"] in label and r["access"] == feature]
            passed = [sum(r[op] == "ok" for r in block) for op in ("first", "final")]
            n = sum(r["charged"] for r in block)
            fields = ("changed","denied","read","focus","commands","sent","received","total","charged")
            print(label, feature, passed, {k:sum(r[k] for r in block) for k in fields},
                  "price", n/passed[1] if passed[1] else None,
                  "time", round(median(r["elapsed_ns"]/1e9 for r in block),2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path, help="execute checked answers through both compilers")
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.record and not args.kit):
        parser.error("keep assertions, use --record only with --kit")
    sealed()
    file = ROOT / "grades.json"
    if args.kit:
        verify_kit(args.kit)
        result = grades(args.kit)
        assert not any(row["status"] == "refused" and row["python"] != row["b4"] for row in result.values())
        if args.record:
            save(file, result)
        else:
            assert json.loads(file.read_text()) == result
    values = list(rows_for(json.loads(file.read_text())))
    assert len(values) == 24
    if args.record:
        path = ROOT / "scores.csv"
        assert not path.exists()
        write(path, values)
    else:
        assert read(ROOT / "scores.csv") == [{k:str(v) for k,v in row.items()} for row in values]
    summary(values)
