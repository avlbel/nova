"""Recount archived Queue commands. A local syntax comparison, never a new trial."""
from argparse import ArgumentParser
from collections import Counter
from difflib import unified_diff
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("NOVA_RETRY_ROOT", HERE.parent)).resolve(strict=True)
sys.path.insert(0, str(ROOT))

from cards import digest, edit, source, schedule, FORMS
from runpy import run_path
hashes = run_path(str(ROOT / "seal.py"))["hashes"]
from desk import check, command, read_log, STALE
from records import count, table, LIVE
from compiler01 import Compiler
from reader import tokens
from syntax01 import Parser

SEATS = ("p00", "p15", "p16", "p17")
REJECT = "E_SYNTAX 59:24 expected '{', got 'if'"
DIAG = "Ошибка 1/3. " + REJECT


def audit():
    # Keep the original root, source versions, terminal, and measurement protocol.
    assert hashes() == json.loads((ROOT / "locked.json").read_text())
    actions = list(count())
    stored = table(ROOT / "checks/actions.csv")
    assert len(actions) == 48
    assert stored == [{k: str(v) for k, v in r.items()} for r in actions]
    assert sum(r["commands"] for r in actions) == 196
    assert sum(r["errors"] for r in actions) == 4
    assert all(r["stale"] == r["complete"] == 1 for r in actions)
    assert [r["seat"] for r in actions if r["errors"]] == list(SEATS)
    assert all(r["task"] == "Q" and r["order"] == "QW" for r in actions if r["errors"])

    attempts = table(ROOT / "checks/attempts.csv")
    assert len(attempts) == sum(r["edits"] for r in actions) == 100
    rejected = [r for r in attempts if r["verdict"] != "ok"]
    assert [r["seat"] for r in rejected] == list(SEATS)
    assert all(r["verdict"] == REJECT for r in rejected)
    expected = iter(attempts)
    for seat in schedule():
        for event in read_log(LIVE, seat):
            if event["args"][0] != "edit":
                continue
            row = next(expected)
            assert (row["seat"], row["verdict"]) == (seat, event["verdict"])
            t = row["task"]
            raw = edit(t, source(t, int(row["block"])), event["args"][1])
            assert digest(raw) == row["sha"]
    assert next(expected, None) is None

    for r, saved in zip(actions, table(ROOT / "score/per_task.csv"), strict=True):
        assert all(saved[k] == str(v) for k, v in r.items())
        assert saved["initial"] == saved["correct"] == saved["final_try"] == "1"
        assert int(saved["initial_try"]) == 1 - r["errors"]
    checked = Counter()
    for row in table(ROOT / "score/price.csv"):
        if row["metric"] == "correct" and row["scope"] in ("W", "Q", "all"):
            checked[row["scope"], row["mode"]] += 1
            chosen = [r for r in actions if r["mode"] == row["mode"]
                      and row["scope"] in (r["task"], "all")]
            assert len(chosen) == int(row["success"])
            assert sum(r["input2"] + r["output2"] for r in chosen) == int(row["total2"])
    assert checked == {(scope, mode): 1 for scope in ("W", "Q", "all") for mode in FORMS}
    return actions, attempts


def explicit(text):
    """Expand only the unique three-line pattern in the four rejected sources."""
    lines = text.splitlines(keepends=True)
    head, body, close = lines[58:61]
    assert text.count("} else if ") == 1
    indent = " " * 16
    assert head.startswith(indent + "} else if ") and head.endswith(" {\n")
    assert body == indent + "    result = saved[b]\n" and close == indent + "}\n"
    inner = indent + "    " + head.split("else ", 1)[1]
    lines[58:61] = [indent + "} else {\n", inner, "    " + body, "    " + close, close]
    return "".join(lines)


def lex(text):
    # Include line separators that the parser actually sees, omit positions and EOF.
    return [word for word, _ in Parser(text).items if word]


def c11(text):
    return Compiler(text, opt_ranges=True).build(library=True)


def control(seat, text, manual):
    expanded = explicit(text)
    assert lex(text) != lex(manual)
    assert lex(expanded) != lex(manual)
    # Verify both actual branches around the first failure. The op 6 patch is untouched.
    before, after = text.splitlines(), manual.splitlines()
    assert before[:56] == after[:56] and before[61:] == after[62:]
    assert before[52].strip() == "if op == 5 || op == 7 {"
    assert "q[mark].id == saved[b]" in before[54]
    assert before[67].strip().startswith("if op == 6")
    assert before[84].strip() == "if victim != 0 {"
    assert before[85].strip() == "result = q[victim].id"
    assert before[56].strip() == after[59].strip() == "if op == 5 {"
    assert before[57].strip() == after[60].strip() == "victim = mark"
    assert before[59].strip() == after[57].strip() == "result = saved[b]"
    condition = "dep == 0 || q[dep].id != q[mark].dependency_id"
    old = "saved[b] != 0 && (" + condition + ")" if seat == "p16" else condition
    assert before[58].strip() == "} else if " + old + " {"
    assert after[56].strip() == "if op == 5 || " + condition + " {"
    assert not any("else if" in s for s in after)
    left, right = c11(expanded), c11(manual)
    assert left != right
    # Deliberately only mask quoted positions. This never changes the archived C.
    masked = [re.sub(r'"[0-9]+:[0-9]+"', '"?"', c) for c in (left, right)]
    assert masked[0] != masked[1]
    return dict(module_o200k=[tokens(src) for src in (text, expanded, manual)],
                module_lexemes=[len(lex(src)) for src in (text, expanded, manual)],
                module_sha256=[digest(src.encode()) for src in (text, expanded, manual)],
                generated_c_sha256=[digest(c.encode()) for c in (left, right)],
                generated_c_bytes=[len(c.encode()) for c in (left, right)],
                same_c_without_positions=masked[0] == masked[1])


def pair(seat, attempts, checks):
    events = read_log(LIVE, seat)
    assert [r["args"][0] for r in events[:5]] == ["card", "edit", "edit", "update", "edit"]
    first, second = events[1:3]
    assert (first["verdict"], first["text"]) == (REJECT, DIAG)
    assert (second["verdict"], second["text"]) == ("ok", STALE)
    archived = [r for r in attempts if r["seat"] == seat and r["task"] == "Q"]
    assert [(r["block"], r["phase"], r["attempt"]) for r in archived] == [
        ("-1", "first", "1"), ("-1", "first", "2"), (str(schedule()[seat][0]), "final", "1")]
    attempts_raw = [edit("Q", source("Q", -1), e["args"][1]) for e in (first, second)]
    assert [check(raw) for raw in attempts_raw] == [REJECT, "ok"]
    assert [digest(raw) for raw in attempts_raw] == [r["sha"] for r in archived[:2]]
    assert ("Q", -1, archived[0]["sha"]) not in checks
    for r in archived[1:]:
        data = checks["Q", int(r["block"]), r["sha"]]
        assert set(data) == {"native", "asan_ubsan"}
        for verdicts in data.values():
            assert verdicts == dict(probe="ok", short="ok", wide="ok", churn="ok")
    result = control(seat, *(raw.decode() for raw in attempts_raw))
    assert ("Q", -1, result["module_sha256"][1]) not in checks
    cost = tokens(command(seat, first["args"]))
    response = tokens(first["text"]+"\n")
    retry = tokens(command(seat, second["args"]))
    delta = "".join(unified_diff(first["args"][1].splitlines(True), second["args"][1].splitlines(True),
                                 fromfile=seat+"/attempt-1", tofile=seat+"/attempt-2", n=1))
    return dict(seat=seat, rejected_command=cost, diagnostic=response,
                rejected_pair=cost+response, retry_command=retry, **result), delta


def report():
    actions, attempts = audit()
    checks = {(t, b, sha): meta for t, b, sha, meta in map(json.loads,
              (ROOT / "checks/checks.jsonl").read_text().splitlines())}
    assert len(checks) == 52
    rows, diffs = zip(*(pair(seat, attempts, checks) for seat in SEATS))
    assert len({r["module_sha256"][0] for r in rows}) == 4
    assert rows[1]["module_sha256"][2] == rows[2]["module_sha256"][2]
    assert len({r["module_sha256"][2] for r in rows}) == 3
    total = {field: sum(row[field] for row in rows)
             for field in ("rejected_command", "diagnostic", "rejected_pair", "retry_command")}
    for group in ("affected", "queue", "all"):
        subset = [r for r in actions if group == "all" or
                  (r["task"] == "Q" and (group == "queue" or r["seat"] in SEATS))]
        price2 = sum(r["input2"] + r["output2"] for r in subset)
        total[group] = dict(tasks=len(subset), tokens=price2/2,
                            share_percent=round(200 * total["rejected_pair"]/price2, 4))
    order = Counter((r["order"], r["errors"]) for r in actions if r["task"] == "Q")
    assert order == {("QW", 1): 4, ("QW", 0): 8, ("WQ", 0): 12}
    result = dict(module_order=["rejected", "expanded_in_memory", "actual_retry"],
                  c_order=["expanded_in_memory", "actual_retry"], totals=total, pairs=rows)
    return {"results.json": json.dumps(result, indent=1) + "\n", "changes.diff": "".join(diffs)}


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--new", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.new and (args.new.exists() or args.new.resolve().is_relative_to(ROOT.parents[2])):
        p.error("--new requires a fresh directory outside the checkout")
    files = report()
    if args.new:
        args.new.mkdir()
        for name, text in files.items():
            (args.new / name).write_bytes(text.encode())
    else:
        for name, text in files.items():
            assert (HERE / name).read_bytes() == text.encode(), name
    print(json.dumps(json.loads(files["results.json"])["totals"], indent=1))
