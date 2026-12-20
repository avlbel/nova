"""Audit each emitted guarded sum against a frozen, independent re-emitter."""

import argparse
from collections import Counter
import csv
from pathlib import Path
import subprocess as sp
import tempfile

from count_audit import (
    units,
    SIMPLE,
    TALLY,
    FILTER,
    HERE,
    Error,
    digest,
    optimize,
    validate,
)
from test_irreduce01 import SENSOR, BIND
from reduction import lower
import view_validate
import reduce_validate


def sources():
    yield from units()
    yield "+tally", TALLY
    yield "+filter", FILTER
    yield "+simple", SIMPLE
    yield "+sensor", SENSOR
    yield "+changed", SENSOR.replace("1009", "1024")
    yield "+store", BIND + "\n" + SENSOR
    yield "+input", view_validate.MODULE
    for bits in (32, 64):
        yield "+prefix" + str(bits), reduce_validate.module(bits)
    yield (
        "+multiple",
        SIMPLE.replace("var j:", "var other: usize = 0\n    var j:").replace(
            "hash = hash + keys[j]",
            "hash = hash + keys[j]\n        other = keys[j] + other",
        ),
    )


def measure(text, mode, path):
    reserve = mode if mode in ("plain", "view") else None
    stream = mode == "stream"
    row = dict(input=digest(text), mode=mode, sums=0, reserved=0, views=0, output="")
    try:
        old, _ = optimize(text, prove_count=True, stream=stream, compact=True)
    except Error as original:
        try:
            optimize(
                text,
                prove_count=True,
                prove_sum=True,
                reserve=reserve,
                stream=stream,
                compact=True,
            )
        except Error as e:
            assert (e.code, str(e)) == (original.code, str(original))
            row.update(status=e.code)
            if path:
                validate(
                    path,
                    True,
                    True,
                    e,
                    None,
                    None,
                    count=True,
                    prove_sum=True,
                    reserve=reserve,
                    fusion="stream" if stream else None,
                )
            return row
        raise AssertionError("diagnostic disappeared")
    current, graphs = optimize(
        text,
        prove_count=True,
        prove_sum=True,
        reserve=reserve,
        stream=stream,
        compact=True,
    )
    code = current.build(True)
    expected, sites, bulk = lower(
        text, stream=stream, reserve=bool(reserve), snapshot=reserve == "view"
    )
    assert current.info == old.info and code == expected
    for name, t in current.trace.items():
        prev = old.trace[name]
        for k in (
            "overflow_checks_removed",
            "index_checks_removed",
            "count_sites",
            "fused",
            "storage_bits",
        ):
            assert t[k] == prev[k], (name, k)
        sites_here = [(pos, u) for fn, pos, u in sites if fn == name]
        assert sites_here == [(s["site"], s["upper"]) for s in t["sum_bounds"]]
        assert sites_here == [
            (op.site, current.plans[name].elements[1])
            for op in graphs[name].ops
            if op.proof == "capacity bound"
        ]
        row["sums"] += len(sites_here)
        lines = current.done[name].splitlines()
        for pos, u in sites_here:
            suffix = f',"overflow","{pos}");'
            checks = [s for s in lines if s.endswith(suffix)]
            assert len(checks) == 1 + int(t["fused"]), (name, pos, checks)
            assert all(
                s.startswith(
                    f"if (NOVA_LIMIT(size_t) > SIZE_MAX / UINT64_C({u})) check("
                )
                for s in checks
            )
        if reserve:
            info = t["reserve"]
            assert info["applied"] == (name in bulk)
            row["reserved"] += int(info["applied"])
            assert ("snapshot" in info) == ("nova_input=" in current.done[name])
            row["views"] += int("snapshot" in info)
        if not sites_here and name not in bulk:
            assert current.done[name] == old.done[name]
    if path:
        validate(
            path,
            True,
            True,
            None,
            current,
            code,
            count=True,
            prove_sum=True,
            reserve=reserve,
            fusion="stream" if stream else None,
        )
        for cc in ("cc", "clang"):
            sp.run(
                [cc, "-std=c11", "-fsyntax-only", "-x", "c", "-"],
                input=code,
                text=True,
                check=True,
            )
    row.update(status="ok", output=digest(code))
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli", action="store_true")
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    rows = []
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "task.nova" if args.cli else None
        for source, text in sources():
            if path:
                path.write_text(text)
            for mode in ("sum", "stream", "plain", "view"):
                rows.append(dict(source=source, **measure(text, mode, path)))
    if args.record:
        with args.record.open("x", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        with (HERE / "ir_audit.csv").open() as f:
            assert list(csv.DictReader(f)) == [
                {k: str(v) for k, v in row.items()} for row in rows
            ]
    print(Counter(r["status"] for r in rows))
    for mode in ("sum", "stream", "plain", "view"):
        print(
            mode,
            *(
                sum(r[k] for r in rows if r["mode"] == mode)
                for k in ("sums", "reserved", "views")
            ),
        )


if __name__ == "__main__":
    main()
