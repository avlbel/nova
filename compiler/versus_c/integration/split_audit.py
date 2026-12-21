"""Audit CLI decisions and ensure each outlined function retains the old fallback."""

import argparse
from collections import Counter
import csv
from pathlib import Path
import subprocess as sp
import tempfile

from ir_audit import sources, HERE, validate, digest, optimize, Error, SENSOR
from twins import CALLER
from frame_split import split

OPTIONS = dict(compact=True, stream=True, prove_sum=True, prove_count=True)
ATTR = "#if defined(__GNUC__) || defined(__clang__)\n__attribute__((noinline))\n#endif\nstatic "


def corpus():
    yield from sources()
    yield "+twins", SENSOR + CALLER
    yield "+another_use", SENSOR.replace("return total + alerts", "return values.len")
    yield (
        "+early",
        SENSOR.replace(
            "return total + alerts", "if alerts > 0 { return total }\n    return alerts"
        ),
    )
    yield (
        "+call",
        "fn echo(n: usize) -> usize { return n }\n"
        + SENSOR.replace("return total + alerts", "return echo(total)"),
    )
    yield "+flipped", SENSOR.replace("j < values.len", "values.len > j")
    yield (
        "+typed",
        SENSOR.replace("-> usize", "-> bool").replace(
            "return total + alerts", "return total > alerts"
        ),
    )
    yield "+rejected", SENSOR.replace("alerts + 1", "unknown")


def measure(name, text, path, decisions):
    row = dict(
        source=name,
        input=digest(text),
        status="",
        functions=0,
        fused=0,
        split=0,
        output="",
    )
    try:
        old, _ = optimize(text, **OPTIONS)
    except Error as original:
        try:
            optimize(text, split_frame=True, **OPTIONS)
        except Error as e:
            assert (e.code, str(e)) == (original.code, str(original))
            row["status"] = e.code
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
                    fusion="stream",
                    split=True,
                )
            return row
        raise AssertionError("diagnostic disappeared")
    current, _ = optimize(text, split_frame=True, **OPTIONS)
    assert current.info == old.info
    code = current.build(True)
    assert current.done.keys() == old.done.keys()
    for k, item in current.trace.items():
        info = item["split"]
        assert {a: b for a, b in item.items() if a != "split"} == old.trace[k]
        row["functions"] += 1
        row["fused"] += int(item["fused"])
        decisions[info.get("keep", "applied")] += 1
        if not info["applied"]:
            assert old.done[k] == current.done[k]
            continue
        row["split"] += 1
        assert item["fused"] and info["fallback"] == "stream"
        old_body = old.done[k].replace(" fn_" + k + "(", " nova_slow_" + k + "(", 1)
        assert current.done[k].startswith(ATTR + old_body)
        hot = current.done[k][len(ATTR + old_body) :]
        assert "leave_frame(" not in hot and "return nova_slow_" + k + "(" in hot
        assert "nova_lane->capacity" in hot
    if row["split"]:
        ref, names = split(text)
        assert set(names) == set(current.slow)
        assert code.replace(ATTR, "static __attribute__((noinline)) ") == ref
    else:
        assert old.build(True) == code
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
            fusion="stream",
            split=True,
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


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cli", action="store_true")
    p.add_argument("--record", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    rows = []
    decisions = Counter()
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "task.nova" if args.cli else None
        for key, text in corpus():
            if path:
                path.write_text(text)
            rows.append(measure(key, text, path, decisions))
    if args.record:
        with args.record.open("x", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    else:
        with (HERE / "split_audit.csv").open() as f:
            assert list(csv.DictReader(f)) == [
                {k: str(v) for k, v in r.items()} for r in rows
            ]
    print(Counter(r["status"] for r in rows))
    print(
        "functions, fused, split",
        *(sum(r[k] for r in rows) for k in ("functions", "fused", "split")),
    )
    print(decisions)
