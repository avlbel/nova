"""Preflight the assignment, coverage and reachable evidence budgets."""

from pathlib import Path
import json
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.fields.case import (
    HERE,
    KEYS,
    SLICES,
    LIMIT,
    LAUNCH,
    SEATS,
    ARMS,
    digest,
    lookup,
    upstream,
    draft,
    module,
    contract,
)
from trials.fields.play import card, evidence, token_counter, delivery
from impact.terms.registry import Version, dump


def setup(path):
    tokens = token_counter()
    launch = {seat: tokens(LAUNCH.format(tool="work/terms/" + seat)) for seat in SEATS}
    cards = {}
    for m, fields in SLICES.items():
        names = [f[0] for f in fields]
        query = lookup(m, "find", [" / "])
        assert set(query.split()) >= set(names)
        search = tokens(query) + tokens(lookup(m, "read", query.split()))
        direct = tokens(lookup(m, "read", names))
        total = tokens(lookup(m, "read", KEYS[m[0]]))
        assert search <= LIMIT < total
        spec = dict(
            search=search,
            direct=direct,
            total=total,
            base=digest(module(m, upstream(m))),
            draft=digest(module(m, draft(m))),
        )
        for arm in ARMS:
            text, n = card(m, arm, tokens)
            wire, report = evidence(m, arm)
            assert n == tokens(report) and n + direct <= LIMIT
            assert "тесты ok" in text
            if arm != "tests":
                shown, deep, late = names
                assert report == evidence(m, "full")[1]
                assert [
                    line.split()[0] for line in report.splitlines()[1:] if "неизвестно" in line
                ] == [deep]
                assert shown + " 0..4095 нарушено" in report
                assert (late + " 0..8191 нарушено" in report) == (m[1] == "3")
                assert ("full" in json.loads(wire)) == (arm == "full" or m[1] == "1")
                assert ("update" in json.loads(wire)) == (arm == "link" and m[1] == "3")
            spec[arm] = dict(
                card=digest(text + "\n"), report=n, wire=tokens(wire), tokens=tokens(text + "\n")
            )
        cards[m] = spec
    return dict(
        launch=launch,
        seats={s: list(v) for s, v in SEATS.items()},
        cards=cards,
        grader=digest(path.read_text()),
        terminal=digest((HERE / "play.py").read_text()),
        cases=digest((HERE / "case.py").read_text()),
    )


def prepare():
    times = {}
    for label, op in [
        ("create", lambda m: Version(dump(contract(m)))),
        ("full", lambda m: delivery(m, "full")),
        ("link", lambda m: delivery(m, "link")),
    ]:
        start = perf_counter_ns()
        for _ in range(500):
            for m in SLICES:
                op(m)
        times[label] = perf_counter_ns() - start
    return times


if __name__ == "__main__":
    data = setup(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "oracle.py")
    if len(sys.argv) > 1:
        with (HERE / "sealed.json").open("x") as f:
            print(json.dumps(data | {"ns_per_500_sets": prepare()}, indent=2), file=f)
    else:
        saved = json.loads((HERE / "sealed.json").read_text())
        saved.pop("ns_per_500_sets")
        assert saved == data
    for m, row in data["cards"].items():
        print(m, row["search"], row["direct"], *(row[arm]["tokens"] for arm in ARMS))
