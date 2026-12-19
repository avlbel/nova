"""Freeze the entire handout and check that either treatment can solve the task."""

from functools import lru_cache
import json
from pathlib import Path
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.weave.case import (
    HERE,
    SEATS,
    DATA,
    LAUNCH,
    compact,
    digest,
    contract,
    module,
    KEYS,
    SPECIAL,
    LIMIT,
    FORMS,
    formulas,
    lookup,
)
from trials.weave import play


def search(m, form):
    table = dict(formulas(m, form))
    queries = {
        s[i:j] for s in table.values() for i in range(len(s)) for j in range(i + 1, len(s) + 1)
    }
    need = set(SPECIAL[m])

    def options():
        for q in queries:
            found = {k for k, t in table.items() if q in t}
            for label, hits in (("+", found), ("-", table.keys() - found)):
                if hits >= need:
                    yield len(hits - need), len(q), label, q

    extra, _, sign, q = min(options())
    return dict(substrings=len(queries), extra=extra, sign=sign, query=q)


def setup(path):
    tokens = play.token_counter()
    intro = {s: tokens(LAUNCH.format(tool="work/weave/" + s)) for s in SEATS}
    cards = {}
    costs = {}
    for m in DATA:
        req = compact(contract(m))
        short = play.summary(m, "plain")
        raw = play.expand(short.rstrip())
        assert [line.split()[0] for line in raw.splitlines()[1:] if "нарушено" in line] == [
            SPECIAL[m][0]
        ]
        assert [line.split()[0] for line in raw.splitlines()[1:] if "неизвестно" in line] == [
            SPECIAL[m][2]
        ]
        assert SPECIAL[m][1] + " 0..4095 выполнено" in raw
        costs[m] = dict(
            spec=tokens(req),
            spec_sha256=digest(req),
            tests=0,
            fold=tokens(short),
            report_sha256=digest(short),
        )
        for form in FORMS:
            assert play.summary(m, form) == short
            best = search(m, form)
            assert (best["extra"] == 0) == (form == "plain")
            q = "lane" if form == "plain" else "2"
            hits = lookup(m, form, "find", [q])
            keys = [k for k in KEYS[m] if k not in hits.split()]
            assert set(keys) >= set(SPECIAL[m]) and len(keys) == 3 + best["extra"]

            def price(keys):
                return tokens(lookup(m, form, "read", keys))

            assert price(KEYS[m]) > LIMIT >= price(keys) + tokens(hits)
            assert price(SPECIAL[m]) + tokens(short) <= LIMIT
            source = module(m, form, DATA[m][0])
            costs[m][form] = dict(
                **best,
                original=tokens(source),
                sha256=digest(source),
                whole=price(KEYS[m]),
                special=price(SPECIAL[m]),
                find=tokens(hits),
                read=price(keys),
            )

    # Cache identical module responses only for offline handout verification.
    report, check = play.summary, play.public
    try:
        play.summary = lru_cache(None)(report)
        play.public = lru_cache(None)(check)
        for s, (_, order, arm) in SEATS.items():
            text, charges = play.packet(order, arm, tokens)
            assert charges == {m: costs[m][arm.split("_")[1]] for m in DATA}
            cards[s] = digest(text + "\n")
    finally:
        play.summary, play.public = report, check
    return dict(
        oracle=digest(path.read_text()),
        launch=intro,
        packets=cards,
        costs=costs,
        seats={k: list(v) for k, v in SEATS.items()},
    )


def prepare():
    start = perf_counter_ns()
    for _ in range(500):
        for m in DATA:
            compact(contract(m))
    return perf_counter_ns() - start


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if len(sys.argv) > 1:
        result = setup(Path(sys.argv[1]))
        series = [prepare() for _ in range(21)]
        with (HERE / "sealed.json").open("x") as f:
            json.dump(dict(result, ns_per_500_sets=series), f, indent=2)
            f.write("\n")
        print(result["costs"])
    else:
        saved = json.loads((HERE / "sealed.json").read_text())
        timing = saved.pop("ns_per_500_sets")
        assert saved == setup(HERE / "oracle.py")
        assert len(timing) == 21 and min(timing) > 0
        print("verified", saved["costs"])
