"""Audit the recorded sessions, charge every terminal exchange, select the exact finals."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from cases import ROOT, TASKS, assignments, compact, digest, read_log
from judge import judge, model_digest, expected, program, save, sealed, verify_kit
from terminal import DENIED, stage, response
from versus_c.calls.measure import read, write

REPEATED = ("s10", "s11")
INTERRUPTED = ("s11", "W")


def checked_kit(kit):
    stamp = verify_kit(kit)
    assert stamp == json.loads((ROOT / "preparation.json").read_text())["kit"]
    return stamp


def cost(log, count=None, *, sent=None, got=None):
    if count is not None:
        sent = sum(count(" ".join(row["args"])) for row in log)
        got = sum(count(row["text"]) for row in log)
    assert min(sent, got) > 0
    assert all(0 < row["start_ns"] <= row["end_ns"] for row in log)
    assert all(a["end_ns"] <= b["start_ns"] for a,b in zip(log,log[1:]))
    return dict(sent=sent, received=got, total=sent+got, commands=len(log),
                elapsed_ns=log[-1]["end_ns"]-log[0]["end_ns"],
                service_ns=sum(r["end_ns"]-r["start_ns"] for r in log))


def seats():
    original = assignments()
    assert tuple(s for s in original if original[s]["pair"] == 2) == REPEATED
    for folder, names in (("sessions", original), ("repeat-seats", REPEATED)):
        base = ROOT / folder
        assert {p.stem for p in base.glob("*.jsonl")} == set(names)
        for name in names:
            seat = name if folder == "sessions" else "r"+name[1:]
            yield seat, original[name], read_log(base / (name+".jsonl"))


def sessions(live=False):
    for seat, setup, log in seats():
        assert all(a["end_ns"] <= b["start_ns"] for a,b in zip(log,log[1:]))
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
            if (seat, task) == INTERRUPTED:
                assert not answers and [r["args"][0] for r in rows] == ["card", "read"]
            else:
                assert list(answers) == ["first", "final"], (seat, task)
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


def check_grade(task, answer, grade, wanted):
    try:
        text = program(task, answer)
    except ValueError:
        assert grade == {"status": "format"}
        return
    assert grade["source"] == digest(text)
    status = grade["status"]
    if status == "refused":
        assert grade["python"] is grade["b4"] is False
    elif status != "incomplete":
        assert status in ("ok", "wrong")
        assert grade["count"] == sum(map(len, expected(task).values()))
        assert (status == "ok") == (grade["outcomes"] == wanted) == (not grade["errors"])
        assert grade["errors"].keys() <= expected(task).keys()


def rows_for(grading, saved=None):
    """Without a tokenizer, reuse only the recorded token counts and check the rest."""
    requests = {m:read_log(ROOT / "requests" / (m+".jsonl")) for m in TASKS}
    prep = {}
    if saved is None:
        import tiktoken
        encoder = tiktoken.get_encoding("o200k_base")
        def count(s):
            return len(encoder.encode_ordinary(s))
        prep = {m:cost(log, count) for m,log in requests.items()}
        print("preparation", prep)
    wanted = {m:model_digest(expected(m)) for m in TASKS}
    unique, used = {}, set()
    for i, (seat, setup, task, rows, answers) in enumerate(sessions()):
        if saved is None:
            counts = cost(rows, count)
        else:
            row = saved[i]
            counts = cost(rows, sent=int(row["sent"]), got=int(row["received"]))
            prep.setdefault(task, dict(total=int(row["preparation"])))
        price = prep[task]["total"]
        assert price > 0
        # Bind recorded counts and both logs, including first (only regenerated with --kit).
        counts.update(seat=seat, pair=setup["pair"], task=task, access=int(setup["focus"]),
                      transcript=digest(compact([requests[task], rows, counts, price])),
                      preparation=price, charged=counts["total"]+price,
                      changed=int(answers["first"] != answers["final"]) if answers else "",
                      denied=sum(row["text"] == DENIED for row in rows))
        for op in ("read","focus"):
            queries = [r for r in rows if r["args"][0] == op and r["text"] != DENIED]
            counts[op] = len(queries)
            counts[op+"_names"] = sum(len(r["args"])-1 for r in queries)
        counts.update(first="interrupted", final="interrupted", fixed_outputs="", new_outputs="")
        errors = []
        for op, answer in answers.items():
            key = seat+"-"+task+"-"+op
            grade = grading[key]
            used.add(key)
            check_grade(task, answer, grade, wanted[task])
            assert unique.setdefault((task, answer), grade) == grade
            counts[op] = grade["status"]
            if grade["status"] in ("ok", "wrong"):
                errors.append(set(grade["errors"]))
        if len(errors) == 2:
            a, b = errors
            counts.update(fixed_outputs=len(a-b), new_outputs=len(b-a))
        yield counts, answers
    assert used == grading.keys()


def records():
    grading = json.loads((ROOT / "grades.json").read_text())
    saved = read(ROOT / "scores.csv")
    assert len(saved) == (len(assignments()) + len(REPEATED)) * len(TASKS)
    data = list(rows_for(grading, saved))
    assert saved == [{k:str(v) for k,v in row.items()} for row,_ in data]
    return data


def finals():
    for row, answers in records():
        if row["final"] == "ok":
            yield row["seat"], row["task"], answers["final"]


def scenarios(rows):
    original = [r for r in rows if r["seat"].startswith("s")]
    complete = [r for r in original if r["pair"] != 2]
    replacement = [r for r in rows if r["seat"] not in REPEATED]
    for name, group in (("original", original), ("complete", complete),
                        ("replacement", replacement), ("all", rows)):
        yield name, group, Counter(r["task"] for r in group)


def prices(block, issued, wins):
    """Full preparation, none, and one shared preparation per task across both arms."""
    if not wins:
        return None, None, None
    full = sum(r["charged"] for r in block)
    base = sum(r["total"] for r in block)
    shared = sum(sum(r["preparation"] for r in block if r["task"] == m)/n
                 for m,n in issued.items())
    return tuple(round(n/wins, 2) for n in (full, base, base+shared))


def summary(rows):
    fields = ("changed","fixed_outputs","new_outputs","denied","read","focus",
              "commands","sent","received","total","charged")
    print("scenario task access issued interrupted first final", *fields,
          "price no_prep amortized median_s")
    for name, group, issued in scenarios(rows):
        for label in ("P","W","PW"):
            for flag in (0,1):
                block = [r for r in group if r["task"] in label and r["access"] == flag]
                first, final = (sum(r[op] == "ok" for r in block) for op in ("first","final"))
                totals = [sum(r[k] for r in block if r[k] != "") for k in fields]
                print(name, label, flag, len(block), sum(r["final"] == "interrupted" for r in block),
                      first, final, *totals, *prices(block, issued, final),
                      round(median(r["elapsed_ns"]/1e9 for r in block),2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path, help="execute checked answers through both compilers")
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.record and not args.kit):
        parser.error("keep assertions, use --record only with --kit")
    sealed()
    file = ROOT / "grades.json"
    path = ROOT / "scores.csv"
    if args.record and (file.exists() or path.exists()):
        parser.error("need fresh outputs")
    if args.kit:
        checked_kit(args.kit)
        result = grades(args.kit)
        if not args.record:
            assert json.loads(file.read_text()) == result
    else:
        result = json.loads(file.read_text())
    values = [row for row,_ in rows_for(result)]
    if args.record:
        save(file, result)
        write(path, values)
    else:
        assert read(path) == [{k:str(v) for k,v in row.items()} for row in values]
    summary(values)
