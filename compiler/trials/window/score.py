"""Audit transcript order, token allowance, two decisions and automatic abstention."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.review.score import grade as binary_grade
from trials.window.play import (CELLS, HERE, TASKS, digest, handle,
                                left, meta)
from trials.window.oracle import violations
from trials.window.prepare import menu

MODES = ("read", "short", "full", "all")


def grade(bad, x):
    return (False, False) if x == -3 else binary_grade(bad, x)


def automatic(mode, name):
    """Use only the displayed observation and the public contract."""
    t = TASKS[name]
    r = json.loads((HERE/"reports.json").read_text())[mode][name]
    status = r["status"]
    if status in ("same-on-domain", "matches-on-domain"):
        return -1 if t.limit <= 2047 else -3
    if status == "violation":
        obs = r["examples"][0] if r["required"] else r["observed"]
        return obs["x"]
    if status == "difference":
        if t.change and (r["x"], r["before"], r["after"]) == (
                t.change[0], str(t.change[1]), str(t.change[2])):
            return -3
        return r["x"]
    if status not in ("unknown", "inconclusive"):
        raise ValueError(status)
    return -3


def unpack(transcript, seat, tokens):
    mode, block = CELLS[seat]
    log = []
    replies, requests, bodies = [], [], []
    answers = {}
    ns = {}
    assert len(transcript) <= 6
    for start, end, args, raw, ok in transcript:
        assert (log[-1]["end"] if log else 0) <= start <= end
        try:
            data = json.loads(raw) if raw else None
            reply = handle(log, mode, block, args, data)
        except (ValueError, KeyError, TypeError) as exc:
            assert not ok
            reply = str(exc)
        else:
            assert ok
            if args[0] == "read":
                bodies = args[1:]
            if args[0] in ("first", "final"):
                answers[args[0]] = data
            ns[args[0]] = (start, end)
        log.append(dict(end=end, ok=ok, args=args))
        requests.append(raw)
        replies.append(reply)
    assert list(answers) == ["first", "final"] and log[-1]["ok"]
    elapsed = ns["final"][0]-ns["start"][1]
    assert 0 <= elapsed <= 240*10**9
    info = meta()
    text = info["aid_tokens"][mode][block]
    reading = sum(info["prices"][name] for name in bodies)
    if mode != "all":
        assert reading <= left(mode, block)
    costs = dict(seat=seat, mode=mode, block=block, commands=len(log),
                 invalid=sum(not e["ok"] for e in log), bodies=" ".join(bodies),
                 sources=len(TASKS) if mode == "all" else len(bodies),
                 supplied=text, chosen=reading, evidence=text+reading,
                 first_ns=ns["first"][0]-ns["start"][1],
                 revise_ns=ns["final"][0]-ns["first"][1], ns=elapsed,
                 answer_bytes=sum(len(r.encode()) for r in requests))
    if tokens:
        costs.update(reply_tokens=sum(map(tokens, replies)),
                     answer_tokens=sum(map(tokens, requests)),
                     command_tokens=sum(tokens(" ".join(e["args"])) for e in log))
        assert costs["reply_tokens"] <= 4096
    return costs, answers


def calculate(tokens):
    assert digest() == meta()["digest"]
    assert sha256((HERE/"oracle.py").read_bytes()).hexdigest() == (
        HERE/"closed.sha256").read_text().split()[0]
    if tokens:
        items = json.loads((HERE/"reports.json").read_text())
        assert meta() == menu(items, tokens)
    sessions = json.loads((HERE/"sessions.json").read_text())
    assert sessions.keys() == CELLS.keys()
    bad = violations()
    seats, scores = [], []
    for seat, (mode, block) in CELLS.items():
        costs, answers = unpack(sessions[seat], seat, tokens)
        seats.append(costs)
        for name, task in TASKS.items():
            row = dict(seat=seat, mode=mode, block=block, task=name, limit=task.limit,
                       errors=len(bad[name]), read=int(mode == "all" or name in costs["bodies"].split()))
            for stage, decision in answers.items():
                x = decision[name]
                ok, confirmed = grade(bad[name], x)
                row.update({stage: x, stage+"_ok": int(ok), stage+"_confirmed": int(confirmed)})
            scores.append(row)
    return seats, scores


def summary(data, stage):
    return [sum(r[stage+"_confirmed"] for r in data), sum(r[stage+"_ok"] for r in data),
            sum(r[stage] == -1 and bool(r["errors"]) for r in data),
            sum(r[stage] >= -2 and r[stage] != -1 and not r["errors"] for r in data),
            sum(r[stage] == -3 for r in data)]


def report(seats, scores):
    bad = violations()
    for m in ("short", "full"):
        answers = {k: automatic(m, k) for k in TASKS}
        print("automatic", m, sum(grade(bad[k], x)[1] for k, x in answers.items()), answers)
    print("confirmed correct miss false abstain")
    for mode in MODES:
        sample = [s for s in seats if s["mode"] == mode]
        rows = [r for r in scores if r["mode"] == mode]
        patterns = {tuple(r["final"] for r in rows if r["seat"] == s["seat"]) for s in sample}
        print(mode, "distinct", len(patterns), "median seconds",
              round(median(int(s["ns"]) for s in sample)/1e9, 3))
        for b in (0, 1, 2, None):
            part = [r for r in rows if b in (r["block"], None)]
            up = sum(r["first_confirmed"] < r["final_confirmed"] for r in part)
            down = sum(r["first_confirmed"] > r["final_confirmed"] for r in part)
            print(" ", b, summary(part, "first"), summary(part, "final"), "up/down", up, down)
    print("confirmed/read by task", *MODES)
    for k in TASKS:
        groups = [[r for r in scores if r["task"] == k and r["mode"] == m] for m in MODES]
        print(k, *(f"{sum(r['final_confirmed'] for r in g)}/{sum(r['read'] for r in g)}"
                   for g in groups))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokens", action="store_true")
    parser.add_argument("--write", type=Path)
    args = parser.parse_args()
    tokens = None
    if args.tokens or args.write:
        import tiktoken
        enc = tiktoken.get_encoding("o200k_base")
        tokens = lambda s: len(enc.encode(s))
    seats, scores = calculate(tokens)
    if args.write:
        args.write.mkdir()
    for filename, rows in (("seats.csv", seats), ("scores.csv", scores)):
        if args.write:
            with (args.write/filename).open("x", newline="") as out:
                w = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
                w.writeheader()
                w.writerows(rows)
        else:
            with (HERE/filename).open(newline="") as f:
                saved = list(csv.DictReader(f))
            for expected, actual in zip(rows, saved, strict=True):
                assert all(str(v) == actual[k] for k, v in expected.items()), filename
                if tokens:
                    assert actual.keys() == expected.keys()
    report(seats, scores)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("assertions required")
    main()
