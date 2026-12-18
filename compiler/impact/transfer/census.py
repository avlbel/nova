"""Count all mutation positions. No C runs and no consumer queries in this model."""
from impact.transfer.cases import FAMILIES


def visible_count(f, k, d):
    """Count witnesses by arithmetic of the fixed templates, independently of sampling."""
    if f == "shift":
        return 0 if k == 0 else 8 + int(k <= 8)
    if f == "blocked":
        return 8 * int(k < 128 and d == 1)
    if f == "local":
        return 8 * int(d == 1)
    if f == "mixed":
        return 8 if d == 1 else int(k >= 128)
    if f == "tariff":
        return 8 * int(d == 1 or k % 4 == 2)
    if f == "prefix":
        return 8 * int(d == 1 or k < 64)
    if f == "bucket":
        return 8 * int(d == 8 or k >= 192 or k % 8 == 7)
    if f == "stride":
        return 8 * int(d == 8 or k % 2 == 1)
    raise ValueError(f)


def forecast(f, k, d, queries):
    # All arguments on supported paths are below 256. Only argument k can expose the edit.
    return int(f not in ("shift", "local") and visible_count(f, k, d) > 0 and k in queries)


def summarize(rows):
    orders = {}
    for r in rows:
        key = r["family"], r["method"]
        args = tuple(map(int, r["arguments"].split())) if r["method"] != "full" else range(2048)
        assert args == orders.setdefault(key, args)
    for f in FAMILIES:
        for d in (1, 8):
            for q in range(4):
                ks = range(q * 64, (q + 1) * 64)
                hits = {m: {k for k in ks if forecast(f, k, d, orders[f, m])}
                        for m in ("scan", "priority", "full")}
                yield dict(family=f, delta=d, quarter=q, pairs=len(ks),
                           changed=sum(visible_count(f, k, d) > 0 for k in ks),
                           scan=len(hits["scan"]), priority=len(hits["priority"]), full=len(hits["full"]),
                           gains=len(hits["priority"] - hits["scan"]),
                           losses=len(hits["scan"] - hits["priority"]))
