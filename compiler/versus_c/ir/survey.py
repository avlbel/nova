"""Re-run the same corpus with and without normalization, counting actual C guards."""

import csv
import subprocess as sp
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import ir01
import propagate01
from nova01 import Compiler, Error
from versus_c.propagate.survey import sources


def measure(baseline, compiled):
    sp.run(
        ["cc", "-std=c11", "-x", "c", "-fsyntax-only", "-"],
        input=compiled.build(library=True),
        text=True,
        check=True,
    )
    total = [0] * 5
    for name, old in baseline.done.items():
        new = compiled.done[name]
        counts = [
            old.count(key) - new.count(key) for key in ('"overflow"', "index_of(")
        ]
        data = compiled.trace[name]
        assert counts == [
            data["overflow_checks_removed"],
            data["index_checks_removed"],
        ], name
        packed = bool(data["storage_bits"])
        cells = (
            len(data["local"])
            if packed and isinstance(data["local"], list)
            else int(packed)
        )
        row = [*counts, int(packed), cells, int(packed or any(counts))]
        total = [a + b for a, b in zip(total, row)]
    return total


def reuse(graphs):
    by_guard = {}
    for name, ir in graphs.items():
        for v in ir.ops:
            if v.guard is not None:
                by_guard.setdefault((name, v.guard), []).append(v.op)
    shared = [ops for ops in by_guard.values() if {"binary", "index"} <= set(ops)]
    return [len(by_guard), len(shared), sum(map(len, shared))]


def run():
    rows = []
    for key, source in sources():
        base = Compiler(source, compact=False)
        try:
            base.build(library=True)
        except Error as e:
            rows.append([key, e.code, *([0] * 19)])
            continue
        row = [key, "ok", len(base.done)]
        normalized, graphs = ir01.optimize(source)
        for compiler in [
            propagate01.optimize(source)[0],
            ir01.optimize(source, normalize=False)[0],
            normalized,
        ]:
            row.extend(measure(base, compiler))
        row.extend(reuse(graphs))
        rows.append(row)
    with (HERE / "survey.csv").open("w", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            [
                "source",
                "base",
                "functions",
                *(
                    f"{mode}_{col}"
                    for mode in ("previous", "ir", "normalized")
                    for col in (
                        "overflow",
                        "index",
                        "packed_functions",
                        "arrays",
                        "changed_functions",
                    )
                ),
                "guards",
                "shared_guards",
                "shared_sites",
            ]
        )
        writer.writerows(rows)
    for assembly in (False, True):
        group = [r for r in rows if r[0].startswith("assembly/") == assembly]
        print(
            "assemblies" if assembly else "files",
            len(group),
            sum(r[1] == "ok" for r in group),
            [sum(c) for c in list(zip(*group))[2:]],
        )


if __name__ == "__main__":
    run()
