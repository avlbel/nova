"""Experimental argument substitution and single-route preimages for Nova 0.1."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.guards.extract import extract
from impact.guards.study import DOMAIN, select

MAX = 2**64 - 1


def inverse(plan, value):
    """Exact preimage for floor(floor(x/a) % m / b), with at most one modulus."""
    if type(value) is not int or not 0 <= value <= MAX:
        raise ValueError("usize required")
    if plan.reason:
        return dict(status="unknown", reason=plan.reason)
    if not plan.routes:
        return dict(status="empty")
    if len(plan.routes) != 1 or plan.routes[0][1] or plan.arguments is None:
        return dict(status="unknown", reason="need one unconditional argument")
    a, m, b = 1, None, 1
    for op, n in plan.arguments[0].steps:
        if op not in ("/", "%"):
            return dict(status="unknown", reason="unsupported inverse operation")
        if op == "%":
            if m is not None:
                return dict(status="unknown", reason="multiple moduli")
            m = n
        elif m is None:
            a *= n
        else:
            b *= n
    # Products here are mathematical integers, not emitted usize arithmetic.
    lo, hi = b * value, b * (value + 1) - 1
    if m is not None:
        hi = min(hi, m - 1)
    first, last = a * lo, min(MAX, a * (hi + 1) - 1)
    if first > last:
        return dict(status="empty")
    return dict(status="known", first=first, last=last, period=None if m is None else a*m)


def select_inputs(changed, plan):
    """One witness per route, then other matches, then the old direct probes."""
    direct = select(changed)
    if plan.reason:
        return direct
    matches, leaders, seen = [], [], set()
    for x in DOMAIN:
        call = plan.call_at(x)
        if call is None or call[1] not in changed:
            continue
        matches.append(x)
        if call[0] not in seen:
            seen.add(call[0])
            leaders.append(x)
    return list(dict.fromkeys(leaders + matches + direct))[:3]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("entry")
    parser.add_argument("target")
    parser.add_argument("--preimage", type=int)
    args = parser.parse_args()
    plan = extract(args.before.read_text(), args.after.read_text(), args.entry, args.target, arguments=True)
    result = plan.summary()
    if args.preimage is not None:
        if not 0 <= args.preimage <= MAX:
            parser.error("--preimage expects a 64-bit usize")
        result["preimage"] = inverse(plan, args.preimage)
    print(json.dumps(result, indent=2))
    sys.exit(int(bool(plan.reason) or result.get("preimage", {}).get("status") == "unknown"))
