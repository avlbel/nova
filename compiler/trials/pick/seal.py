"""Publish pre-trial handouts, assignment, prices and oracle commitment."""
import json
from pathlib import Path
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.pick.case import (HERE, SEATS, DATA, LAUNCH, compact, digest, packet, prices, contract,
                              branches, module)
from trials.pick.play import token_counter


def setup(oracle):
    tokens = token_counter()
    fees = prices(tokens)
    intro = {s:tokens(LAUNCH.format(tool="work/pick/"+s)) for s in SEATS}
    cards = {s:digest(packet(order, fees)+"\n") for s,(_, order, _) in SEATS.items()}
    cost = {}
    for m in DATA:
        req = compact(contract(m))
        cost[m] = dict(spec_tokens=tokens(req), original_tokens=tokens(module(m,branches(m))),
                       spec_sha256=digest(req))
    return dict(oracle=digest(oracle.read_text()), prices=fees, launch=intro,
                packets=cards, costs=cost, seats={k:list(v) for k,v in SEATS.items()})


def prepare():
    start = perf_counter_ns()
    for _ in range(500):
        for m in DATA:
            compact(contract(m))
    return perf_counter_ns()-start


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if len(sys.argv) > 1:
        result = setup(Path(sys.argv[1]))
        series = [prepare() for _ in range(21)]
        with (HERE/"sealed.json").open("x") as f:
            json.dump(dict(result, ns_per_500_sets=series), f, indent=2)
            f.write("\n")
    else:
        saved = json.loads((HERE/"sealed.json").read_text())
        timing = saved.pop("ns_per_500_sets")
        assert saved == setup(HERE/"oracle.py")
        assert len(timing) == 21 and min(timing)>0
        print("verified", saved["costs"])
