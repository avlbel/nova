"""Verify the frozen journals, grades, visible exchanges and scope answers."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.scope.case import HERE, SEATS, METHODS, DATA, LIMIT, COMMANDS, SECONDS, digest
from trials.scope.oracle import BROKEN, NESTED, controls, grade
from trials.scope.play import answer, submitted, token_counter
from trials.scope.seal import setup
from versus_c.calls.measure import read, write


def sessions():
    logs = json.loads((HERE / "sessions.json").read_text())
    sealed = json.loads((HERE / "sealed.json").read_text())
    assert list(logs) == list(SEATS) and sealed["seats"] == {
        s: list(row) for s, row in SEATS.items()
    }
    assert sealed["oracle"] == digest((HERE / "oracle.py").read_text())
    for s, log in logs.items():
        statuses = [e["status"] for e in log]
        assert len(log) <= COMMANDS and log[0]["args"] == ["start"]
        assert log[0]["sha256"] == sealed["packets"][s]
        assert all(e["start"] <= e["end"] for e in log)
        assert all(a["end"] <= b["start"] for a, b in zip(log, log[1:]))
        assert log[-1]["start"] - log[0]["end"] <= SECONDS * 10**9
        assert all(
            set(e["charges"]) <= DATA.keys() and min(e["charges"].values(), default=0) >= 0
            for e in log
        )
        assert all(sum(e["charges"].get(m, 0) for e in log) <= LIMIT for m in DATA)
        assert statuses.count("first") <= 1 and statuses.count("final") <= 1
        if "final" in statuses:
            assert statuses[-1] == "final" and "first" in statuses
    return logs, sealed


def quiz(m, text):
    fields = text.split(":")
    if len(fields) != 3:
        return (0, 0, 0)
    refusal, bound, violations = fields
    return (
        int(refusal == NESTED[m]),
        int(bound == "2048"),
        int(sorted(violations.split(",")) == sorted(BROKEN[m])),
    )


def exchanges(logs, sealed):
    tokens = token_counter()
    assert setup(HERE / "oracle.py") == {k: v for k, v in sealed.items() if k != "ns_per_500_sets"}
    for s, log in logs.items():
        block, order, arm = SEATS[s]
        extra = 0
        for i, e in enumerate(log):
            status, text, charges = answer(s, log[:i], e["args"], tokens)
            assert (status, tokens(text + "\n"), digest(text + "\n"), charges) == (
                e["status"],
                e["tokens"],
                e["sha256"],
                e["charges"],
            )
            if arm != "tests" and status == "start":
                start = text.index(" и четвёртым аргументом")
                end = text.index("\n", start)
                extra = tokens(text + "\n") - tokens(
                    text[:start] + ". Сводок нет." + text[end:] + "\n"
                )
            if status == "final" and arm != "tests":
                extra += tokens(" ".join(e["args"])) - tokens(" ".join(e["args"][:4]))
        received = sealed["launch"][s] + sum(e["tokens"] for e in log)
        sent = sum(tokens(" ".join(e["args"])) for e in log)
        first = next((e for e in log if e["status"] == "first"), log[-1])

        def spent(op):
            return sum(sum(e["charges"].values()) for e in log if e["status"] == op)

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
            reports=spent("start"),
            quiz=extra,
            spec=sum(sealed["costs"][m]["spec"] for m in DATA) if arm != "tests" else 0,
            first_ns=first["start"] - log[0]["end"],
            prep_ns=log[0]["end"] - log[0]["start"],
            total_ns=log[-1]["end"] - log[0]["end"],
        )


def hidden(logs):
    for seat, log in logs.items():
        _, order, arm = SEATS[seat]
        replies = {}
        if arm != "tests" and log[-1]["status"] == "final":
            replies = dict(zip(order, log[-1]["args"][-1].split("|")))
        for stage in ("first", "final"):
            texts = submitted(order, log, stage)
            for m in order:
                code = texts.get(m, "")
                kind, changed, inside, outside, unknown, stopped = grade(m, code)
                a, b, c = (
                    quiz(m, replies.get(m, ""))
                    if stage == "final" and arm != "tests"
                    else ("", "", "")
                )
                yield dict(
                    seat=seat,
                    arm=arm,
                    stage=stage,
                    module=m,
                    sha256=digest(code),
                    status=kind,
                    required=changed,
                    other=inside,
                    outside=outside,
                    unknown=unknown,
                    stopped=stopped,
                    refusal=a,
                    bound=b,
                    violations=c,
                )


def tables():
    logs, sealed = sessions()
    costs = read(HERE / "costs.csv")
    checks = read(HERE / "checks.csv")
    assert [r["seat"] for r in costs] == list(SEATS)
    for r in costs:
        s = r["seat"]
        block, order, arm = SEATS[s]
        assert (r["order"], r["arm"], int(r["block"])) == (order, arm, block)
        assert int(r["commands"]) == len(logs[s])
        assert int(r["total"]) == int(r["sent"]) + int(r["received"])
        assert int(r["received"]) == sealed["launch"][s] + sum(e["tokens"] for e in logs[s])
        assert int(r["reports"]) == sum(logs[s][0]["charges"].values())
    matches = {}
    for r in checks:
        s, m, stage = r["seat"], r["module"], r["stage"]
        _, order, arm = SEATS[s]
        assert r["arm"] == arm and stage in ("first", "final") and m in DATA
        code = submitted(order, logs[s], stage).get(m, "")
        assert r["sha256"] == digest(code)
        if r["status"] == "ok":
            assert not any(
                int(r[k]) for k in ("required", "other", "outside", "unknown", "stopped")
            )
        assert (s, m, stage) not in matches
        matches[s, m, stage] = (code, r["status"] == "ok")
    assert len(matches) == len(SEATS) * 6
    return costs, matches


def coverage(arm, exclude=None):
    rows = [
        r
        for r in read(HERE / "checks.csv")
        if r["arm"] == arm and r["stage"] == "final" and SEATS[r["seat"]][0] != exclude
    ]
    return sum(all(r[k] == "1" for k in ("refusal", "bound", "violations")) for r in rows)


def report():
    costs, matches = tables()
    print(
        "arm first final fixed broken edits scope commands denied in out total tokens/ok medians_s"
    )
    for mode in METHODS:
        rows = [r for r in costs if r["arm"] == mode]
        pairs = [
            (matches[r["seat"], m, "first"], matches[r["seat"], m, "final"])
            for r in rows
            for m in DATA
        ]
        counts = Counter((a, b) for (_, a), (_, b) in pairs)
        edited = sum(a != b for (a, _), (b, _) in pairs)
        first = sum(a for (_, a), _ in pairs)
        final = sum(b for _, (_, b) in pairs)
        totals = [
            sum(int(r[k]) for r in rows)
            for k in ("commands", "denials", "received", "sent", "total")
        ]
        times = [
            round(median(int(r[k]) for r in rows) / 1e9, 3)
            for k in ("prep_ns", "first_ns", "total_ns")
        ]
        print(
            mode,
            first,
            final,
            counts[False, True],
            counts[True, False],
            edited,
            coverage(mode) if mode != "tests" else "-",
            *totals,
            round(totals[-1] / final, 2) if final else None,
            *times,
        )
    _, sealed = sessions()
    print("contract generation median us", round(median(sealed["ns_per_500_sets"]) / 500000, 2))


def verify(root=None):
    if root:
        root.mkdir()
    logs, sealed = sessions()
    controls()
    for name, stream in (("costs", exchanges(logs, sealed)), ("checks", hidden(logs))):
        data = list(stream)
        if root:
            write(root / (name + ".csv"), data)
        else:
            assert read(HERE / (name + ".csv")) == [{k: str(v) for k, v in r.items()} for r in data]
        print(name, len(data), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--verify", action="store_true")
    action.add_argument("--run", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.run or args.verify:
        verify(args.run)
    if not args.run:
        report()
