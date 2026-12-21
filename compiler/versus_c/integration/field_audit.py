"""Audit conditional ranges on the split corpus and two held-out programs."""

import argparse
from collections import Counter
import csv
from pathlib import Path

from split_audit import corpus, optimize, Error, HERE, digest
from field_range import analyze
from intervals01 import FULL

EXPECTED = {
    "versus_c/records/page.nova": (16777230, 16777230),
    "versus_c/records/fare.nova": (4189696, 4189696),
    "versus_c/records/raster.nova": (255, 255),
    "versus_c/records/telemetry.nova": (1044225, 4095),
    "versus_c/pipeline/stock.nova": (12285, 12285),
    "shelf": (24569,),
    "clock": (86399, 86399, 256),
}


def modules():
    yield from corpus()
    for key in ("shelf", "clock"):
        yield key, (HERE / f"{key}.nova").read_text()


def audit(name, text):
    row = dict(
        source=name, input=digest(text), status="", functions=0, reads="", output=""
    )
    try:
        comp, graphs = optimize(text, compact=True)
    except Error as original:
        try:
            optimize(text, compact=True)
        except Error as other:
            assert (original.code, str(original)) == (other.code, str(other))
        else:
            raise AssertionError(name)
        row["status"] = original.code
        return row, 0
    code = comp.build(True)
    record = []
    maxima = []
    for key, ir in graphs.items():
        before = ir.dump()
        facts = analyze(ir)
        assert before == ir.dump()
        for f in facts:
            store, read, counter, limit = (
                ir.ops[i] for i in (f.store, f.read, f.counter, f.limit)
            )
            assert read.interval == FULL and store.root == read.root
            assert limit.id == 0
            assert all(use["arguments"] == [FULL] for use in comp.trace[key]["calls"])
            low, high = f.interval
            assert low == (5 if name == "shelf" else 0)
            maxima.append(high)
            record.append(
                f"{key}@{store.site}->{read.site}.{read.tag}[{low}..{high}]?{counter.tag}<{limit.tag}.len"
            )
    assert tuple(maxima) == EXPECTED.get(name, ()), name
    other = optimize(text, compact=True)[0]
    assert (
        other.build(True) == code
        and other.trace == comp.trace
        and other.info == comp.info
    )
    row.update(
        status="ok", functions=len(graphs), reads=" ".join(record), output=digest(code)
    )
    return row, len(record)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    rows, counts = zip(*(audit(k, t) for k, t in modules()))
    if args.record:
        with args.record.open("x", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        with (HERE / "field_audit.csv").open() as f:
            assert list(csv.DictReader(f)) == [
                {k: str(v) for k, v in r.items()} for r in rows
            ]
    print(Counter(r["status"] for r in rows))
    print(
        "modules, functions, selected, reads",
        len(rows),
        sum(r["functions"] for r in rows),
        sum(map(bool, counts)),
        sum(counts),
    )


if __name__ == "__main__":
    main()
