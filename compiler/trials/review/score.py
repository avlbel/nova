"""Audit the submitted decisions. --tokens also checks saved protocol token counts."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.review.oracle import violations
from trials.review.play import CELLS, TASKS, HERE, handle
from trials.review.prepare import digest


def grade(errors, answer):
    """Correct decision, then correct decision with evidence on rejection."""
    accepted = answer == -1
    decision = (not errors) == accepted
    return decision, decision and (accepted or answer in errors)


def replay(tokens):
    assert digest() == (HERE/"packet.sha256").read_text().strip()
    assert sha256((HERE/"oracle.py").read_bytes()).hexdigest() == (
        HERE/"closed.sha256").read_text().split()[0]
    logs = json.loads((HERE/"sessions.json").read_text())
    assert logs.keys() == CELLS.keys()
    bad = violations()
    seats, scores = [], []
    for seat, (mode, rev) in CELLS.items():
        log = []
        events = logs[seat]
        replies, requests = [], []
        for cmd, (start, end, raw) in zip(("start", "first", "final"), events, strict=True):
            assert (log[-1]["end"] if log else 0) <= start <= end
            data = json.loads(raw) if raw else None
            reply = handle(log, mode, rev, [cmd], data)
            log.append(dict(end=end, ok=True, args=[cmd], data=data))
            replies.append(reply)
            requests.append(raw)
        duration = events[2][0]-events[0][1]
        assert duration <= 240*10**9
        who = dict(seat=seat, mode=mode, reverse=int(rev))
        costs = dict(**who, commands=len(log), ns=duration, first_ns=events[1][0]-events[0][1],
                     final_ns=events[2][0]-events[1][1],
                     answer_bytes=sum(len(r.encode()) for r in requests))
        if tokens:
            costs.update(start_tokens=tokens(replies[0]), second_tokens=tokens(replies[1]),
                         reply_tokens=sum(map(tokens, replies)), answer_tokens=sum(map(tokens, requests)))
            assert costs["reply_tokens"] <= 6000
        seats.append(costs)
        for k, task in TASKS.items():
            row = dict(**who, task=k, limit=task.limit, errors=len(bad[k]),
                       example=min(bad[k], default="-"))
            for stage, event in zip(("first", "final"), log[1:], strict=True):
                x = event["data"][k]
                decision, confirmed = grade(bad[k], x)
                row[stage] = x
                row[stage+"_ok"] = int(decision)
                row[stage+"_confirmed"] = int(confirmed)
            scores.append(row)
    return seats, scores


def report(rows, seats):
    for mode in ("read", "short", "full"):
        sample = [s for s in seats if s["mode"] == mode]
        print(mode, "median seconds", round(median(int(s["ns"]) for s in sample)/1e9, 3),
              "second tokens", [s["second_tokens"] for s in sample])
        for block in (0, 1, None):
            data = [r for r in rows if r["mode"] == mode and block in (None, r["reverse"])]
            print("  block", block, len(data), end=" ")
            for p in ("first", "final"):
                print(p, sum(r[p+"_ok"] for r in data), sum(r[p+"_confirmed"] for r in data),
                      "miss", sum(r[p] == -1 and bool(r["errors"]) for r in data),
                      "false", sum(r[p] != -1 and not r["errors"] for r in data), end=" ")
            up = sum(r["first_confirmed"] < r["final_confirmed"] for r in data)
            down = sum(r["first_confirmed"] > r["final_confirmed"] for r in data)
            print("up/down", up, down)
        patterns = {tuple(r["final"] for r in rows if r["seat"] == s["seat"]) for s in sample}
        print("  distinct final", len(patterns))
    print("task errors example | confirmed first/final (read short full)")
    for k in TASKS:
        rs = [r for r in rows if r["task"] == k]
        print(k, rs[0]["errors"], rs[0]["example"], *[
            tuple(sum(r[p+"_confirmed"] for r in rs if r["mode"] == m) for p in ("first", "final"))
            for m in ("read", "short", "full")])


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
    seats, scores = replay(tokens)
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
            if filename == "seats.csv":
                seats = saved
    report(scores, seats)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("assertions required")
    main()
