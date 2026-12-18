"""Two-stage target requests for a known straight-line plan, independent of the corpus."""
from dataclasses import dataclass

from impact.budget.sampling import Selection
from impact.guards.study import DOMAIN
from impact.returns.effects import MAX, Trap
from impact.reuse.plan import select, replay

METHODS = ("flat", "joint", "packed", "confirm", "split")


@dataclass
class Run:
    selection: Selection
    batches: list
    answers: dict


def valid(value):
    return isinstance(value, Trap) or (type(value) is int and 0 <= value <= MAX)


def schedule(plan, method, cap, fetch):
    """fetch(tuple_of_distinct_arguments) -> {argument: (before, after)}."""
    if method not in METHODS or type(cap) is not int or cap < 0 or plan.reason:
        raise ValueError("need a known plan, method and nonnegative limit")
    batches, pairs = [], {}

    def request(args):
        if not args:
            return {}
        if len(pairs) + len(args) > cap or len(set(args)) != len(args) or pairs.keys() & set(args):
            raise ValueError("overlapping or oversized requests")
        batch = tuple(args)
        response = fetch(batch)
        if not isinstance(response, dict) or set(response) != set(batch):
            raise ValueError("wrong target keys")
        for a, pair in response.items():
            if type(a) is not int or not isinstance(pair, tuple) or len(pair) != 2 or not all(map(valid, pair)):
                raise ValueError("wrong paired outcome")
        batches.append(batch)
        data = {a: response[a] for a in batch}
        pairs.update(data)
        return data

    if method in ("flat", "joint"):
        return Run(select(plan, cap, method == "joint", request), batches, pairs)

    calls = [tuple(e.value(x) for e in plan.before.arguments) for x in DOMAIN]
    partners = {}
    for args in calls:
        for a in args:
            group = partners.setdefault(a, {})
            for b in args:
                if b != a:
                    group[b] = None
    candidates = [a for a in partners if plan.delta.matches(a)]
    # When no candidate needs a distinct partner, no answer can influence the order.
    size = 0
    if method != "packed" and any(partners[a] for a in candidates):
        size = min(len(candidates), cap if method == "confirm" else (cap+1)//2)
    if size:
        request(candidates[:size])

    order = dict.fromkeys(pairs)
    for a, (old, new) in pairs.items():
        if old != new:
            order.update(partners[a])
    remaining = candidates[size:]
    order.update(dict.fromkeys(remaining))
    for a in remaining:
        order.update(partners[a])
    order.update(dict.fromkeys(partners))
    request(list(order)[size:cap])

    answers = [{a: v[rev] for a, v in pairs.items()} for rev in (0, 1)]
    predictions, reserve, steps = {}, [], 0
    for x, args in enumerate(calls):
        if not all(a in pairs for a in args):
            reserve.append(x)
            continue
        v, _, n = replay(plan.before, x, answers[0])
        w, _, m = replay(plan.after, x, answers[1])
        predictions[x] = v, w
        steps += n + m
    visible = [x for x, (v, w) in predictions.items() if v != w]
    xs = list(dict.fromkeys(visible + reserve + list(DOMAIN)))[:3]
    s = Selection("partial" if reserve else "complete", len(partners), list(pairs),
                  predictions, steps, visible, xs)
    return Run(s, batches, pairs)
