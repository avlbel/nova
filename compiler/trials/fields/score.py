"""Audit participant logs, first and last grades and costs of all attempts."""

import argparse
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.fields.case import HERE, SEATS, SLICES, ARMS, COMMANDS, LIMIT, SECONDS, digest
from trials.fields.play import answer, current, evidence, submitted, token_counter
from trials.fields.seal import setup
from trials.fields.oracle import controls, grade
from versus_c.calls.measure import read, write


def sessions():
    logs = json.loads((HERE / "sessions.json").read_text())
    sealed = json.loads((HERE / "sealed.json").read_text())
    assert list(logs) == list(SEATS)
    assert sealed["seats"] == {s: list(v) for s, v in SEATS.items()}
    for key, file in (("grader", "oracle.py"), ("cases", "case.py"), ("terminal", "play.py")):
        assert digest((HERE / file).read_text()) == sealed[key]
    for s, log in logs.items():
        _, series, arm = SEATS[s]
        assert len(log) <= COMMANDS and log[0]["args"] == ["start"]
        assert log[0]["sha256"] == sealed["cards"][series + "1"][arm]["card"]
        assert all(e["start"] <= e["end"] for e in log)
        assert all(a["end"] <= b["start"] for a, b in zip(log, log[1:]))
        assert log[-1]["start"] - log[0]["end"] <= SECONDS * 10**9
        for i, e in enumerate(log):
            assert e["module"] == current(s, log[:i]) and e["module"] in SLICES
            assert set(e["charges"]) <= SLICES.keys() and min(e["charges"].values(), default=0) >= 0
        for m in SLICES:
            assert sum(e["charges"].get(m, 0) for e in log) <= LIMIT
            seq = [
                e["status"] for e in log if e["module"] == m and e["status"] in ("first", "final")
            ]
            assert seq in ([], ["first"], ["first", "final"])
    return logs, sealed


def exchanges(logs, sealed):
    tokens = token_counter()
    assert setup(HERE / "oracle.py") == {k: v for k, v in sealed.items() if k != "ns_per_500_sets"}
    for s, log in logs.items():
        block, series, arm = SEATS[s]
        wire = reports = swap = 0
        for i, e in enumerate(log):
            status, text, charges = answer(s, log[:i], e["args"], tokens)
            assert (status, tokens(text + "\n"), digest(text + "\n"), charges) == (
                e["status"],
                e["tokens"],
                e["sha256"],
                e["charges"],
            )
            if arm != "tests" and status in ("start", "final") and charges:
                m = next(iter(charges))
                msg, report = evidence(m, arm)
                assert text.count(msg) == 1
                alt = evidence(m, "full" if arm == "link" else "link")[0]
                swap += tokens(text.replace(msg, alt) + "\n") - e["tokens"]
                wire += e["tokens"] - tokens(text.replace(msg, "") + "\n")
                reports += tokens(report)
        received = sealed["launch"][s] + sum(e["tokens"] for e in log)
        sent = sum(tokens(" ".join(e["args"])) for e in log)
        first = next((e for e in log if e["status"] == "first"), log[-1])

        def spent(op):
            return sum(sum(e["charges"].values()) for e in log if e["status"] == op)

        yield dict(
            seat=s,
            arm=arm,
            block=block,
            series=series,
            commands=len(log),
            received=received,
            sent=sent,
            total=received + sent,
            reading=spent("read"),
            search=spent("find"),
            denials=sum(e["status"] == "denied" for e in log),
            reports=reports,
            wire=wire,
            swap=swap,
            first_ns=first["start"] - log[0]["end"],
            prep_ns=log[0]["end"] - log[0]["start"],
            tools_ns=sum(e["end"] - e["start"] for e in log),
            total_ns=log[-1]["end"] - log[0]["start"],
        )


def hidden(logs):
    for seat, log in logs.items():
        block, series, arm = SEATS[seat]
        for j in "123":
            m = series + j
            deep = SLICES[m][1][0]
            before = []
            for e in log:
                if e["module"] == m and e["status"] == "first":
                    break
                if e["module"] == m and e["status"] == "read":
                    before.extend(e["args"][1:])
            selected = {r[0] for r in SLICES[m]} & set(before)
            final = next((e for e in log if e["module"] == m and e["status"] == "final"), None)
            quiz = final["args"][2] if final and arm != "tests" else ""
            name, _, bound = quiz.partition(":")
            for stage in ("first", "final"):
                expr = submitted(m, log, stage)
                status, n, t, v, u, e, o, h = grade(m, expr)
                yield dict(
                    seat=seat,
                    arm=arm,
                    block=block,
                    module=m,
                    stage=stage,
                    expr=digest(expr) if expr is not None else "",
                    status=status,
                    wrong_rule=n,
                    wrong_page=t,
                    visible=v,
                    unknown=u,
                    extended=e,
                    other=o,
                    stops=h,
                    read_special=len(selected),
                    read_rest=len(set(before)) - len(selected),
                    named=int(name == deep),
                    coverage=int(bound == ("all" if j == "3" else "4096")),
                )


def tables():
    logs, _ = sessions()
    costs = read(HERE / "costs.csv")
    checks = read(HERE / "checks.csv")
    assert [r["seat"] for r in costs] == list(SEATS)
    matches = {}
    for s, r in zip(SEATS, costs, strict=True):
        block, series, arm = SEATS[s]
        assert (r["series"], r["arm"], int(r["block"])) == (series, arm, block)
        assert int(r["received"]) + int(r["sent"]) == int(r["total"])
        assert int(r["commands"]) == len(logs[s])
    assert len(checks) == 6 * len(SEATS)
    for r in checks:
        s, m, stage = r["seat"], r["module"], r["stage"]
        block, series, arm = SEATS[s]
        assert (m[0], r["arm"], int(r["block"])) == (series, arm, block)
        assert stage in ("first", "final") and (s, m, stage) not in matches and m in SLICES
        code = submitted(m, logs[s], stage)
        assert (digest(code) if code is not None else "") == r["expr"]
        matches[s, m, stage] = code, r["status"] == "ok"
    return costs, matches


def report():
    costs, matches = tables()
    for arm in ARMS:
        rows = [r for r in costs if r["arm"] == arm]

        def total(key):
            return sum(int(r[key]) for r in rows)

        def seconds(key):
            return round(median(int(r[key]) for r in rows) / 1e9, 3)

        verdicts = [
            r for r in read(HERE / "checks.csv") if r["arm"] == arm and r["stage"] == "final"
        ]

        def count(column):
            return sum(int(r[column]) for r in verdicts)

        first, last, changed = 0, 0, 0
        for r in verdicts:
            a, b = [matches[r["seat"], r["module"], stage] for stage in ("first", "final")]
            first += a[1]
            last += b[1]
            changed += a[0] != b[0]
        print(
            arm,
            "first/final/changed",
            first,
            last,
            changed,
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
                    "wire",
                    "swap",
                )
            }
        )
        print({k: count(k) for k in ("read_special", "read_rest", "named", "coverage")})
        print(
            "median seconds prep/first/tools/total",
            *[seconds(k) for k in ("prep_ns", "first_ns", "tools_ns", "total_ns")],
        )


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
    if args.save or args.verify:
        verify(args.save)
    report()
