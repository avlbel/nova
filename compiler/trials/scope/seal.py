"""Freeze the experiment, including baseline viability and all participant-facing output."""

from functools import lru_cache
import json
from pathlib import Path
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.scope.case import (
    HERE,
    SEATS,
    DATA,
    LAUNCH,
    compact,
    digest,
    contract,
    branches,
    module,
    NAMES,
    SPECIAL,
    LIMIT,
    prices,
)
from trials.scope import play


def setup(path):
    tokens = play.token_counter()
    fees = prices(tokens)
    costs = {}
    intro = {s: tokens(LAUNCH.format(tool="work/scope/" + s)) for s in SEATS}
    cards = {}
    for m in DATA:
        basic = [k for k in NAMES[m].split() if k not in SPECIAL[m]]
        assert len(basic) == 20 and max(fees[m].values()) <= 55
        whole = tokens(play.lookup(m, "read", basic))
        assert whole > LIMIT
        # A viable tests-only strategy. Search for direct bindings and a
        # composed call, also check the long-domain client named in the task.
        searches = [play.lookup(m, "find", [frag]) for frag in ("let r =", "rule(t)")]
        clients = set(" ".join(searches).split() + [SPECIAL[m][2]])
        assert clients == set(SPECIAL[m])
        required = tokens(play.lookup(m, "read", list(SPECIAL[m])))
        search = sum(map(tokens, searches))
        assert required + search <= LIMIT
        raw = play.summary(m, "full")
        short = play.summary(m, "fold")
        assert play.expand(short.rstrip()) == raw.rstrip()
        assert tokens(short) < tokens(raw) and tokens(raw) + required + search <= LIMIT
        assert {line.split()[0] for line in raw.splitlines()[1:] if "нарушено" in line} == set(
            SPECIAL[m][:2]
        )
        assert [line.split()[0] for line in raw.splitlines()[1:] if "неизвестно" in line] == [
            SPECIAL[m][3]
        ]
        req = compact(contract(m))
        costs[m] = dict(
            original=tokens(module(m, branches(m))),
            ordinary=whole,
            special=required,
            search=search,
            spec=tokens(req),
            spec_sha256=digest(req),
            full=tokens(raw),
            fold=tokens(short),
            tests=0,
        )
    # Cache identical module responses only for offline handout verification.
    report, check = play.summary, play.public
    try:
        play.summary = lru_cache(None)(report)
        play.public = lru_cache(None)(check)
        for s, (_, order, arm) in SEATS.items():
            text, charges = play.packet(order, arm, tokens)
            assert charges == {m: costs[m][arm] for m in DATA}
            cards[s] = digest(text + "\n")
    finally:
        play.summary, play.public = report, check
    return dict(
        oracle=digest(path.read_text()),
        manual=digest((HERE.parent / "pick/oracle.py").read_text()),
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
