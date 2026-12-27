"""Reproduce the fixed writing tasks. Only explicit options run trusted Nova."""
import argparse
import csv
from io import StringIO
import json
from time import perf_counter_ns

from author import answer
import cases
from cases import ENTRIES, key, source
from edit_cases import BASE, case, manifest, schedule
from play import replay
from score import evaluate, render


def expected(oracle, stage, *args):
    numbers = [oracle(x, stage, *args) for x in range(2048)]
    return {name: [r[name] for r in numbers] for name in ENTRIES}


def check_pair(old, proposal, spec, oracle, stage):
    raw = [source(m).encode() for m in (old, proposal)]
    request = dict(checks=[dict(row, hi=2047) for row in spec["checks"]])
    full, selected = {}, {}
    a, first = evaluate(raw, request, run=True, full=True, observations=full)
    b, next_pass = evaluate(raw, request, run=True, reuse_values=True, observations=selected)
    assert a == b and a < 2 and first["checks"] == next_pass["checks"], (first, next_pass)
    assert full == selected and len(full) == 4
    before, goal = expected(oracle, "before"), expected(oracle, stage)
    assert all(v[0] == before[k] for k, v in full.items())
    differences = {k: sum(x != y for x,y in zip(v[1], goal[k], strict=True)) for k,v in full.items()}
    failed = sorted(k for k, n in differences.items() if n)
    if stage == "goal":
        assert a == int(bool(failed))
        assert sorted(r["entry"] for r in first["checks"] if r["status"] == "violation") == failed
    return differences, next_pass["reused"]


def prepare():
    output = {}
    for pair in range(6):
        for task in "AB":
            tag = f"{pair}{task}"
            old, new, spec, oracle, solution = case(pair, task)
            assert len(new) == 32 and sum(solution[k] != new[k] for k in new) == 1
            raw = [source(m).encode() for m in (old, new)]
            code, result = evaluate(raw, spec, run=True, related=True)
            assert code == 1 and not result["related"]["omitted"]
            extended = render(result, paths=True)
            result.pop("related")
            output[tag] = [render(result, paths=True), extended]
            for body, stage in ((new, "after"), (solution, "goal")):
                differences, _ = check_pair(old, body, spec, oracle, stage)
                assert not any(differences.values())
    return output


def submissions():
    for seat, conf in schedule().items():
        file = BASE / "sessions" / (seat+".jsonl")
        log = [json.loads(s) for s in file.read_text().splitlines()]
        replay(seat, log, answer=answer)
        for task in conf["order"]:
            group = [r for r in log if r["task"] == task]
            assert group[0]["command"] == "card" and group[-1]["command"].startswith("fix ")
            fix = group[-1]["command"].split(maxsplit=2)
            pair = conf["pair"]
            new = case(pair, task)[1]
            if fix[1] == "skip":
                proposal = None
            else:
                proposal = dict(new)
                proposal[fix[1]] = fix[2].replace("|", "\n")
            yield seat, task, pair, conf["related"], proposal, group


def grade():
    """Only on reviewed answers. Infrastructure errors stop grading."""
    grades = {}
    for seat, task, pair, _, proposal, _ in submissions():
        old, _, spec, oracle, _ = case(pair, task)
        if proposal is None:
            result = dict(status="skip")
        else:
            raw = source(old).encode(), source(proposal).encode()
            code, ticket = evaluate(raw, spec)
            result = dict(sha256=key(source(proposal)))
            if code:
                result.update(status="unsupported", reason=ticket["reason"])
            else:
                differences, reused = check_pair(old, proposal, spec, oracle, "goal")
                result.update(status="incorrect" if any(differences.values()) else "correct",
                              errors=differences, reused=reused)
        grades[seat+task] = result
    return grades


def costs(grades):
    import tiktoken
    count = tiktoken.get_encoding("o200k_base").encode_ordinary
    rows = []
    for seat, task, pair, related, proposal, group in submissions():
        verdict = grades[seat+task]
        if proposal is not None:
            assert verdict["sha256"] == key(source(proposal))
        sent = sum(len(count(r["command"])) for r in group)
        received = sum(len(count(r["output"])) for r in group)
        card = group[0]["output"]
        row = dict(seat=seat, task=task, pair=pair, related=int(related),
                   correct=int(verdict["status"] == "correct"), commands=len(group),
                   bodies=sum(len(r["command"].split())-1 for r in group[1:-1]),
                   included=card.count("общий текст fn ") + card.count("было fn "),
                   card=len(count(card)), sent=sent, received=received, total=sent+received,
                   elapsed_ns=group[-1]["time_ns"]-group[0]["time_ns"])
        rows.append(row)
    for task in ("A", "B", "AB"):
        for feature in (0, 1):
            subset = [r for r in rows if r["task"] in task and r["related"] == feature]
            ok = sum(r["correct"] for r in subset)
            n = sum(r["total"] for r in subset)
            print(task, feature, ok, len(subset), n, n/ok if ok else None)
    out = StringIO()
    writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def modules():
    for wide in (False, True):
        for pair in range(6):
            for task in "AB":
                old, new, _, oracle = cases.case(pair, task, wide)
                label = f"{'wide' if wide else 'small'}-{pair}{task}"
                yield label+"-before", old, expected(oracle, "before")
                yield label+"-after", new, expected(oracle, "after")
                for name in old:
                    if old[name] != new[name]:
                        body = {**new, name: old[name]}
                        yield label+"-"+name, body, expected(oracle, "after", name)
    for pair in range(6):
        for task in "AB":
            old, new, _, oracle, solution = case(pair, task)
            for tag, module in (("before", old), ("after", new), ("goal", solution)):
                yield f"edit-{pair}{task}-{tag}", module, expected(oracle, tag)
    grades = json.loads((BASE / "grades.json").read_text())
    for seat, task, pair, _, proposal, _ in submissions():
        verdict = grades[seat+task]
        if verdict["status"] == "correct":
            assert key(source(proposal)) == verdict["sha256"]
            yield f"edit-{seat}-{task}", proposal, expected(case(pair, task)[3], "goal")


def b4_inputs():
    seen = {}
    for label, module, outputs in modules():
        digest = key(source(module))
        answers = key(json.dumps(outputs))
        if digest in seen:
            assert seen[digest] == answers
        else:
            seen[digest] = answers
            yield label, module, outputs


def data(name, value, write):
    path = BASE / name
    if isinstance(value, dict):
        value = json.dumps(value, indent=2, ensure_ascii=False)+"\n"
    if write:
        with path.open("x") as f:
            f.write(value)
    else:
        assert path.read_text() == value, path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    for flag in ("prepare", "grade", "save", "verify"):
        modes.add_argument("--"+flag, action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    start = perf_counter_ns()
    if args.prepare or args.verify:
        data("reports.json", prepare(), args.prepare)
    data("sealed.json", manifest(), args.prepare)
    if args.grade or args.verify:
        data("grades.json", grade(), args.grade)
    if args.prepare or args.grade or args.verify:
        print("elapsed_ns", perf_counter_ns() - start)
    else:
        scores = costs(json.loads((BASE / "grades.json").read_text()))
        data("scores.csv", scores, args.save)
