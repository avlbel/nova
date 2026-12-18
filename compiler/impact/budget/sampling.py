"""Fixed batches of target requests, chosen without observing any consumer outputs."""
from dataclasses import dataclass
import hashlib
import heapq
from math import comb

from impact.guards.study import DOMAIN
from impact.returns.effects import predict

METHODS = ("scan", "split", "hash")
LIMITS = (8, 16, 32, 64)


def ordering(args, method):
    """args contains distinct reachable arguments in order of first appearance."""
    if method == "scan":
        return list(args)
    if method == "hash":
        return sorted(args, key=lambda a: hashlib.sha256(f"nova-budget-v1/{a}".encode()).digest())
    if method != "split":
        raise ValueError("unknown sampling method")
    values = sorted(args)
    if len(values) < 2:
        return values
    result = [values[0], values[-1]]
    gaps = [(1-len(values), 0)]
    while gaps:
        negative_width, lo = heapq.heappop(gaps)
        hi = lo - negative_width
        if hi - lo < 2:
            break
        mid = (lo + hi) // 2
        result.append(values[mid])
        heapq.heappush(gaps, (lo-mid, lo))
        heapq.heappush(gaps, (mid-hi, mid))
    return result


def probability(total, hits, limit):
    """At least one argument exposing a difference, sampled without replacement."""
    draws = min(total, limit)
    all_sets = comb(total, draws)
    return (all_sets - comb(total - hits, draws)) / all_sets


@dataclass
class Selection:
    coverage: str
    reachable: int | None
    queries: list
    predictions: dict
    steps: int
    visible: list
    xs: list


def select(effects, method, limit, fetch, *, preferred=None, candidate=None):
    """fetch receives a single tuple of arguments and returns paired target outcomes."""
    if type(limit) is not int or limit < 0:
        raise ValueError("nonnegative integer cap required")
    plan = effects.before
    groups = {}
    if plan.reason:
        reachable, coverage = None, "unknown"
        queries = list(DOMAIN[:limit])
    else:
        for x in DOMAIN:
            a = plan.argument_at(x)
            if a is not None:
                groups.setdefault(a, []).append(x)
        reachable = len(groups)
        order = ordering(groups, method)
        if preferred is not None:
            order.sort(key=lambda a: a not in preferred)
        if candidate is not None:
            order.sort(key=lambda a: not candidate(a))
        queries = order[:limit]
        coverage = "complete" if reachable <= limit else "partial"

    pairs = fetch(tuple(queries)) if queries else {}
    if set(pairs) != set(queries):
        raise ValueError("target batch does not match request")
    predictions = {}
    steps = 0
    if plan.reason:
        reserve = [x for x in queries if pairs[x][0] != pairs[x][1]]
    else:
        for a in queries:
            # One returned value may be consumed differently at each call site or x.
            for x in groups[a]:
                predictions[x], n = predict(effects, x, pairs)
                steps += n
        reserve = [xs[0] for a, xs in groups.items() if a not in pairs]
    visible = sorted(x for x, (v, w) in predictions.items() if v != w)
    xs = list(dict.fromkeys(visible + reserve + list(DOMAIN)))[:3]
    return Selection(coverage, reachable, queries, predictions, steps, visible, xs)
