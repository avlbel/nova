"""Audit raw terminal events and grade both attempts without reading benchmark outcomes."""

import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.blind.case import HERE, SEATS, ARMS, COMMANDS, SECONDS, BUDGET, digest
from trials.blind.play import answer, submitted, token_counter
from trials.blind.seal import seal
from versus_c.calls.measure import read, write

STAGES = ("first", "final")


def sessions():
    logs = json.loads((HERE / "sessions.json").read_text())
    sealed = json.loads((HERE / "sealed.json").read_text())
    assert list(logs) == list(SEATS)
    assert sealed["seats"] == {s: list(v) for s, v in SEATS.items()}
    for name, value in (sealed["files"] | {"oracle.py": sealed["oracle"]}).items():
        assert digest((HERE / name).read_text()) == value
    for s, log in logs.items():
        _, _, m, arm = SEATS[s]
        if not log:
            continue
        assert len(log) <= COMMANDS and log[0]["args"] == ["start"]
        assert log[0]["sha256"] == sealed["tasks"][m]["card"]
        assert sum(e["charge"] for e in log) <= BUDGET
        assert all(e["start"] <= e["end"] and e["charge"] >= 0 and e["tokens"] > 0 for e in log)
        assert all(a["end"] <= b["start"] for a, b in zip(log, log[1:]))
        assert log[-1]["start"] - log[0]["end"] <= SECONDS * 10**9
        seq = [e["status"] for e in log if e["status"] in STAGES]
        assert seq in ([], ["first"], ["first", "final"])
        assert all(e["feedback"] == 0 for e in log if arm == "tests" or e["status"] != "first")
    return logs, sealed


def exchanges(logs, sealed):
    tokens = token_counter()
    for s, log in logs.items():
        block, wave, m, arm = SEATS[s]
        for i, e in enumerate(log):
            status, text, n, extra = answer(s, log[:i], e["args"], tokens)
            assert (status, digest(text + "\n"), tokens(text + "\n"), n, extra) == tuple(
                e[k] for k in ("status", "sha256", "tokens", "charge", "feedback")
            )
        received = sealed["launch"][s] + sum(e["tokens"] for e in log)
        sent = sum(tokens(" ".join(e["args"])) for e in log)
        first = next((e for e in log if e["status"] == "first"), None)
        before = log[: log.index(first)] if first else log

        def spent(op):
            return sum(e["charge"] for e in log if e["status"] == op)

        yield dict(
            seat=s,
            block=block,
            wave=wave,
            module=m,
            arm=arm,
            commands=len(log),
            received=received,
            sent=sent,
            total=received + sent,
            reading=spent("read"),
            search=spent("find"),
            feedback=sum(e["feedback"] for e in log),
            denials=sum(e["status"] == "denied" for e in log),
            launch=sealed["launch"][s],
            card=log[0]["tokens"] if log else 0,
            pre_tokens=sealed["launch"][s]
            + sum(e["tokens"] + tokens(" ".join(e["args"])) for e in before),
            prep_ns=log[0]["end"] - log[0]["start"] if log else "",
            first_ns=first["start"] - log[0]["end"] if first else "",
            tools_ns=sum(e["end"] - e["start"] for e in log),
            total_ns=log[-1]["end"] - log[0]["start"] if log else "",
        )


def hidden(logs, oracle):
    for s, log in logs.items():
        _, _, m, arm = SEATS[s]
        response = next((e["args"][2] for e in log if e["status"] == "final"), "")
        for stage in STAGES:
            code = submitted(log, stage)
            yield dict(
                seat=s,
                module=m,
                arm=arm,
                stage=stage,
                expr=digest(code) if code is not None else "",
                **oracle.grade(m, code),
                response=response if stage == "final" else "",
                coverage=int(stage == "final" and response == oracle.ANSWERS[m]),
            )


def tables():
    logs, sealed = sessions()
    rows = read(HERE / "costs.csv")
    checks = read(HERE / "checks.csv")
    assert [r["seat"] for r in rows] == list(SEATS)
    assert len(checks) == 2 * len(SEATS)
    for r in rows:
        s = r["seat"]
        assert (int(r["block"]), int(r["wave"]), r["module"], r["arm"]) == SEATS[s]
        assert int(r["total"]) == int(r["received"]) + int(r["sent"])
        assert int(r["received"]) == sealed["launch"][s] + sum(e["tokens"] for e in logs[s])
        assert int(r["commands"]) == len(logs[s])
    matches = {}
    for r in checks:
        s, stage = r["seat"], r["stage"]
        assert stage in STAGES and (s, stage) not in matches
        assert SEATS[s][-2:] == (r["module"], r["arm"])
        code = submitted(logs[s], stage)
        assert (digest(code) if code is not None else "") == r["expr"]
        assert r["status"] != "ok" or code is not None
        matches[s, stage] = code, r["status"] == "ok"
    return rows, matches


def _totals(ok, *, include=None, exclude=None, omit=None, rows=None):
    if rows is None:
        rows = tables()[0]
    for arm in ARMS:
        members = [
            r
            for r in rows
            if r["arm"] == arm
            and int(r["wave"]) != omit
            and r["module"] != exclude
            and (include is None or r["module"] == include)
        ]
        total = sum(int(r["total"]) for r in members)
        first, last = [{r["seat"] for r in members if (r["seat"], stage) in ok} for stage in STAGES]
        yield (
            arm,
            dict(
                n=len(members),
                total=total,
                first=len(first),
                passed=len(last),
                gained=len(last - first),
                lost=len(first - last),
                cost=round(total / len(last), 3) if last else None,
            ),
        )


def aggregate(ok, **selection):
    return dict(_totals(ok, **selection))


def report():
    costs, grades = tables()
    checks = read(HERE / "checks.csv")
    valid = {k for k, (_, ok) in grades.items() if ok}
    for arm, result in aggregate(valid, rows=costs).items():
        records = [r for r in costs if r["arm"] == arm]

        def total(k):
            return sum(int(r[k]) for r in records)

        def seconds(k):
            ns = [int(r[k]) for r in records if r[k] != ""]
            return round(median(ns) / 1e9, 6) if ns else None

        print(arm, result)
        print(
            {
                k: total(k)
                for k in (
                    "received",
                    "sent",
                    "commands",
                    "reading",
                    "search",
                    "feedback",
                    "denials",
                    "launch",
                    "card",
                    "pre_tokens",
                )
            }
        )
        print(
            "median seconds prep first tools total",
            *[seconds(k) for k in ("prep_ns", "first_ns", "tools_ns", "total_ns")],
        )
        changes = sum(
            grades[r["seat"], "first"][0] != grades[r["seat"], "final"][0] for r in records
        )
        print(
            "changed",
            changes,
            "coverage",
            sum(int(r["coverage"]) for r in checks if r["arm"] == arm),
        )
        for stage in STAGES:
            print(
                stage,
                dict(
                    Counter(r["status"] for r in checks if r["arm"] == arm and r["stage"] == stage)
                ),
            )


def verify(save=False):
    from trials.blind import oracle

    logs, sealed = sessions()
    assert sealed == seal(oracle)
    oracle.controls()
    results = {"costs": list(exchanges(logs, sealed)), "checks": list(hidden(logs, oracle))}
    if save and any((HERE / (name + ".csv")).exists() for name in results):
        raise ValueError("archive already present")
    for name, rows in results.items():
        path = HERE / (name + ".csv")
        if save:
            write(path, rows)
        assert read(path) == [{k: str(v) for k, v in r.items()} for r in rows]


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    g.add_argument("--save", action="store_true")
    g.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.save or args.verify:
        verify(args.save)
    report()
