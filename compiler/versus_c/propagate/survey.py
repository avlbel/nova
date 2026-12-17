"""Measure coverage on existing standalone Nova translation units."""

import csv
import subprocess as sp
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from nova01 import Compiler, Error
from propagate01 import optimize
from versus_c.demand.native import build


def sources():
    for p in sorted(ROOT.rglob("*.nova")):
        if HERE in p.parents:
            continue
        yield str(p.relative_to(ROOT)), p.read_text()

    def read(key):
        return (ROOT / key).read_text()

    csv_src = read("examples/v01/csv.nova")
    yield (
        "assembly/csv_before",
        (
            csv_src.split("fn csv_into(")[0]
            + read("versus_c/csv/study/before.nova")
            + "\n"
            + csv_src[csv_src.index("fn parse_csv(") :]
        ),
    )
    yield (
        "assembly/text",
        (
            read("versus_c/text/compiled.nova").split("fn read_rows(")[0]
            + read("versus_c/text/readers.nova")
        ),
    )
    yield (
        "assembly/flights",
        (
            csv_src.split("fn main(")[0]
            + read("versus_c/flights/staged.nova")
            + read("versus_c/flights/query.nova")
            + read("versus_c/flights/projected.nova")
        ),
    )
    for fmt in ("csv", "fixed"):
        yield "assembly/reader_" + fmt, build.source(fmt)


def check():
    rows = []
    for key, src in sources():
        try:
            Compiler(src, compact=False).build(library=True)
        except Error as exc:
            rows.append([key, exc.code, 0, 0, 0, 0, 0])
            continue
        c, trace = optimize(src, fuse_lookup=True)
        sp.run(
            ["cc", "-std=c11", "-x", "c", "-fsyntax-only", "-"],
            input=c.build(library=True),
            check=True,
            text=True,
        )
        funcs = trace["functions"].values()
        rows.append(
            [
                key,
                "ok",
                len(funcs),
                sum(f["overflow_checks_removed"] for f in funcs),
                sum(f["index_checks_removed"] for f in funcs),
                sum(bool(f["storage_bits"]) for f in funcs),
                sum(f["fused"] for f in funcs),
            ]
        )
    with (HERE / "survey.csv").open("w", newline="") as out:
        w = csv.writer(out, lineterminator="\n")
        w.writerow(
            ["file", "base", "functions", "overflow", "index", "packed", "fused"]
        )
        w.writerows(rows)
    print(
        len(rows),
        sum(r[1] == "ok" for r in rows),
        [sum(col) for col in list(zip(*rows))[2:]],
    )


if __name__ == "__main__":
    check()
