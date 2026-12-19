"""Audit enrollment, user-visible exchanges, first and last patches and feedback costs."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.hints.case import HERE, SEATS, ARMS, DATA, COMMANDS, LIMIT, SECONDS, digest
from trials.hints.play import EXTRA, answer, current, submitted, token_counter
from trials.hints.seal import seal
from trials.hints.oracle import grade, controls, LARGEST
from versus_c.calls.measure import read, write


def sessions():
    logs = json.loads((HERE / "sessions.json").read_text())
    sealed = json.loads((HERE / "sealed.json").read_text())
    assert list(logs) == list(SEATS)
    assert sealed["seats"] == {s: list(v) for s, v in SEATS.items()}
    for name, value in (sealed["files"] | {"oracle.py": sealed["oracle"]}).items():
        assert digest((HERE / name).read_text()) == value
    for s, log in logs.items():
        _, order, arm = SEATS[s]
        assert len(log) <= COMMANDS and log[0]["args"] == ["start"]
        assert log[0]["sha256"] == sealed["tasks"][order[0]]["cards"][arm][0]
        assert all(e["start"] <= e["end"] for e in log)
        assert all(a["end"] <= b["start"] for a, b in zip(log, log[1:]))
        assert log[-1]["start"] - log[0]["end"] <= SECONDS * 10**9
        for i, e in enumerate(log):
            assert e["module"] == current(s, log[:i]) and e["module"] in DATA
            assert e["charge"] >= 0 and e["feedback"] >= 0
        for m in DATA:
            section = [e for e in log if e["module"] == m]
            assert sum(e["charge"] for e in section) <= LIMIT
            seq = [e["status"] for e in section if e["status"] in ("first", "final")]
            assert seq in ([], ["first"], ["first", "final"])
            assert sum(e["feedback"] > 0 for e in section) <= int(arm != "tests")
    return logs, sealed


def exchanges(logs, sealed):
    tokens = token_counter()
    assert seal(HERE / "oracle.py") == sealed
    for s, log in logs.items():
        block, order, arm = SEATS[s]
        feedback = 0
        instruction = 0
        for i, e in enumerate(log):
            status, text, charge, why = answer(s, log[:i], e["args"], tokens)
            assert (status, tokens(text + "\n"), digest(text + "\n"), charge, why) == (
                e["status"],
                e["tokens"],
                e["sha256"],
                e["charge"],
                e["feedback"],
            )
            if status == "start" and arm != "tests":
                instruction = e["tokens"] - tokens(text.replace(EXTRA[arm], "") + "\n")
            if status == "why":
                feedback += e["tokens"] + tokens("why")
            if status == "first" and arm == "auto":
                feedback += e["tokens"] - tokens(text.splitlines()[0] + "\n")
        received = sealed["launch"][s] + sum(e["tokens"] for e in log)
        sent = sum(tokens(" ".join(e["args"])) for e in log)
        first = next((e for e in log if e["status"] == "first"), log[-1])

        def spent(op):
            return sum(e["charge"] for e in log if e["status"] == op)

        yield dict(
            seat=s,
            arm=arm,
            block=block,
            order=order,
            commands=len(log),
            received=received,
            sent=sent,
            total=received + sent,
            reading=spent("read"),
            search=spent("find"),
            denials=sum(e["status"] == "denied" for e in log),
            reports=sum(bool(e["feedback"]) for e in log),
            feedback=feedback,
            instruction=instruction,
            first_ns=first["start"] - log[0]["end"],
            prep_ns=log[0]["end"] - log[0]["start"],
            tools_ns=sum(e["end"] - e["start"] for e in log),
            total_ns=log[-1]["end"] - log[0]["start"],
        )


def hidden(logs):
    for seat, log in logs.items():
        block, order, arm = SEATS[seat]
        for m in order:
            section = [r for r in log if r["module"] == m]
            final = next((e for e in section if e["status"] == "final"), None)
            response = final["args"][2] if final else ""
            for stage in ("first", "final"):
                expr = submitted(m, log, stage)
                status, hot, cold, others, stops = grade(m, expr)
                yield dict(
                    seat=seat,
                    arm=arm,
                    block=block,
                    module=m,
                    position=order.index(m) + 1,
                    stage=stage,
                    expr=digest(expr) if expr is not None else "",
                    status=status,
                    hot=hot,
                    cold=cold,
                    clients=others,
                    stops=stops,
                    answer=response if stage == "final" else "",
                    coverage=int(stage == "final" and response == LARGEST[m]),
                    received_hint=int(stage == "final" and any(e["feedback"] for e in section)),
                )


def tables():
    logs, _ = sessions()
    costs = read(HERE / "costs.csv")
    checks = read(HERE / "checks.csv")
    assert [r["seat"] for r in costs] == list(SEATS)
    matches = {}
    for s, r in zip(SEATS, costs, strict=True):
        block, order, arm = SEATS[s]
        assert (r["order"], r["arm"], int(r["block"])) == (order, arm, block)
        assert int(r["received"]) + int(r["sent"]) == int(r["total"])
        assert int(r["commands"]) == len(logs[s])
    assert len(checks) == 4 * len(SEATS)
    for r in checks:
        s, m, stage = r["seat"], r["module"], r["stage"]
        block, order, arm = SEATS[s]
        assert (r["arm"], int(r["block"]), int(r["position"])) == (arm, block, order.index(m) + 1)
        assert stage in ("first", "final") and (s, m, stage) not in matches and m in DATA
        code = submitted(m, logs[s], stage)
        assert (digest(code) if code is not None else "") == r["expr"]
        matches[s, m, stage] = code, r["status"] == "ok"
    return costs, matches


def outcomes(ok, exclude=None, order=None):
    costs, grades = tables()
    for arm in ARMS:
        rows = [
            r
            for r in costs
            if r["arm"] == arm
            and int(r["block"]) != exclude
            and (order is None or r["order"] == order)
        ]
        total = sum(int(r["total"]) for r in rows)
        seats = {r["seat"] for r in rows}
        accepted = {(s, m) for s in seats for m in DATA if grades[s, m, "final"][1]}
        n = len(accepted & ok)
        yield dict(
            arm=arm,
            total=total,
            n=2 * len(rows),
            correct=len(accepted),
            passed=n,
            cost=round(total / n, 3) if n else None,
        )


def report():
    costs, grades = tables()
    checks = read(HERE / "checks.csv")
    for arm in ARMS:
        rows = [r for r in costs if r["arm"] == arm]

        def total(key):
            return sum(int(r[key]) for r in rows)

        def seconds(key):
            return round(median(int(r[key]) for r in rows) / 1e9, 3)

        verdicts = [r for r in checks if r["arm"] == arm and r["stage"] == "final"]
        first, last, changed, fixed, broken = 0, 0, 0, 0, 0
        for r in verdicts:
            a, b = [grades[r["seat"], r["module"], stage] for stage in ("first", "final")]
            first += a[1]
            last += b[1]
            changed += a[0] != b[0]
            fixed += not a[1] and b[1]
            broken += a[1] and not b[1]
        print(
            arm,
            "first/final/changed/fixed/broken",
            first,
            last,
            changed,
            fixed,
            broken,
            "coverage",
            sum(int(r["coverage"]) for r in verdicts),
            "tokens/correct",
            round(total("total") / last, 2) if last else None,
        )
        print(
            {
                k: total(k)
                for k in (
                    "received",
                    "sent",
                    "total",
                    "commands",
                    "denials",
                    "reading",
                    "search",
                    "reports",
                    "feedback",
                    "instruction",
                )
            }
        )
        print(
            "median seconds prep/first/tools/total",
            *[seconds(k) for k in ("prep_ns", "first_ns", "tools_ns", "total_ns")],
        )
        print("status", dict(Counter(r["status"] for r in checks if r["arm"] == arm)))


def verify(save=False):
    logs, sealed = sessions()
    controls()
    for name, rows in [("costs", list(exchanges(logs, sealed))), ("checks", list(hidden(logs)))]:
        path = HERE / (name + ".csv")
        if save:
            write(path, rows)
        assert read(path) == [{k: str(v) for k, v in r.items()} for r in rows]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--save", action="store_true")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.save or args.verify:
        verify(args.save)
    report()
