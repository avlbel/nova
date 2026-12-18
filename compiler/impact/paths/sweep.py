"""Model-only position sweep for shift and local, separate from the C experiment."""
import argparse
import csv
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.budget.study import read, packed
from impact.delta.conditions import compare
from impact.delta.selection import rank
from impact.guards.study import DOMAIN
from impact.returns.effects import analyze
from impact.transfer.cases import reference, sources
from impact.transfer.census import visible_count


def select_pair(src, fetch):
    a, b, entry, target = src
    effects = analyze(a, b, entry, target, offsets=True, bindings=True)
    delta = compare(a, b, target)
    assert not effects.before.reason and not delta.reason
    return [rank(effects, delta, fetch, cap, True)[0] for cap in (1, 64)]


def sweep(f, d, k, measured):
    def fetch(args):
        return {arg: (arg % 32, arg % 32 + d * (arg % 256 == k)) for arg in args}

    small, large = select_pair(sources(f, k, d), fetch)
    assert len(large.queries) == 64 and small.queries == large.queries[:1]
    observed = {}
    for x in DOMAIN:
        observed[x] = tuple(reference(f, k, d, x, rev)[1] for rev in (0, 1))
    changed = [x for x, (v, w) in observed.items() if v != w]
    assert len(changed) == visible_count(f, k, d)
    for result in (small, large):
        assert all(pair == observed[x] for x, pair in result.predictions.items())
        assert result.visible == changed
        if changed:
            assert result.xs[0] == changed[0]
    name = f"{f}/{k}/{d}"
    if name in measured:
        r = measured[name]
        assert (r["arguments"], r["xs"], int(r["observed"])) == (
            packed(large.queries), packed(large.xs), len(changed))
    return dict(family=f, delta=d, k=k, changed=len(changed), query=small.queries[0],
                first=changed[0] if changed else "", probe1=small.xs[0], probe64=large.xs[0],
                forecast1=int(bool(small.visible)), forecast64=int(bool(large.visible)),
                measured=int(name in measured))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    opts = parser.parse_args()
    if not __debug__:
        parser.error("verification needs Python assertions")
    measured = {r["name"]: r for r in read(HERE/"matrix.csv") if r["method"] == "both"}
    rows = [sweep(f, d, k, measured) for f in ("shift", "local") for d in (1, 8) for k in range(256)]
    assert sum(r["measured"] for r in rows) == 32
    if opts.out:
        with opts.out.open("x", newline="") as out:
            writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    assert read(opts.out or HERE/"sweep.csv") == [{k: str(v) for k, v in r.items()} for r in rows]
    for f in ("shift", "local"):
        part = [r for r in rows if r["family"] == f]
        print(f, len(part), "changes", sum(bool(r["changed"]) for r in part),
              "forecasts", *(sum(r[key] for r in part) for key in ("forecast1", "forecast64")))
