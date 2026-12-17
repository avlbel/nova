"""Count each candidate once per translation unit and verify both C outputs."""

import csv
import subprocess as sp
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from ir01 import optimize
from nova01 import Compiler, Error
from versus_c.ir_fusion.cases import cases, rejected
from versus_c.propagate.survey import sources


def corpus():
    for key, src in sources():
        if not key.startswith("versus_c/stream/"):
            yield ("assembly" if key.startswith("assembly/") else "file"), key, src
    for group, items in [("prior", cases()), ("prior_decline", rejected())]:
        for key, src in items:
            yield group, key, src
    yield "new", "summary", (HERE / "work.nova").read_text()


def run():
    rows = []
    for group, key, src in corpus():
        try:
            Compiler(src, compact=False).build(library=True)
        except Error as exc:
            rows.append([group, key, exc.code, 0, 0, 0, ""])
            continue
        row = [group, key, "ok"]
        for flag in ["fuse_lookup", "stream"]:
            c, graphs = optimize(src, **{flag: True})
            sp.run(
                ["cc", "-x", "c", "-std=c11", "-fsyntax-only", "-"],
                input=c.build(library=True),
                text=True,
                check=True,
            )
            row.append(sum(t["fused"] for t in c.trace.values()))
        entries = [(name, e) for name, ir in graphs.items() for e in ir.flow]
        row.extend(
            [
                len(graphs),
                " | ".join(
                    f"{name} {e['loops'][0]} {e['loops'][1]} "
                    + (
                        "forward " + e["forward"]
                        if "forward" in e
                        else "keep " + e["keep"]
                    )
                    for name, e in entries
                ),
            ]
        )
        rows.append(row)
    with (HERE / "survey.csv").open("w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(
            ["group", "source", "base", "lookup", "stream", "functions", "decisions"]
        )
        writer.writerows(rows)
    for k in ("file", "assembly", "prior", "prior_decline", "new"):
        group = [r for r in rows if r[0] == k and r[2] == "ok"]
        print(k, len(group), [sum(c) for c in list(zip(*group))[3:6]])


if __name__ == "__main__":
    run()
