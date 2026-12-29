"""Synthetic schedules, cutoffs and corrupt observations. No C compilation or clock."""
from collections import Counter
import csv
from itertools import permutations, product
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from build_cost import (ARMS, COLUMNS, FLAGS, KEYS, PREVIOUS, SEEDS, checks, digest, history,
                        metadata, schedule)
from build_report import decision, medians, process, quartets, summary, table, validate


def reject(fn, *args):
    try:
        fn(*args)
    except (AssertionError, ValueError):
        return
    raise AssertionError("incorrect data accepted")


def orders():
    for key in KEYS:
        seen = set()
        for seed in SEEDS:
            rows = [r[6].split("+") for r in schedule(seed) if r[3:6] == key and r[7] == 0]
            assert len(rows) == 4
            assert Counter(i for r in rows for i in enumerate(r)) == Counter(product(range(4), ARMS))
            assert Counter(p for r in rows for p in zip(r, r[1:])) == Counter(permutations(ARMS, 2))
            seen.update(map(tuple, rows))
        assert len(seen) == 8


def synthetic(control, runs):
    old = history()
    rows = {}
    for task, cc, b in KEYS:
        for name in ARMS:
            key = task, cc, b, name
            ref = dict(old[task, cc, b, "stock" if name in ("root", "direct") else name])
            if name in ("root", "direct"):
                ref["source"] = digest(str((task, b, name)).encode())
            size = dict(stock=100, targeted=160, root=150, direct=151)[name]
            rows[key] = dict(ref, arm=name, object=digest(str(key).encode()), bytes=1000, text=size)
    control.mkdir()
    runs.mkdir()
    log = control / "checked.jsonl"
    log.write_text("".join(json.dumps(r) + "\n" for r in rows.values()))
    env = dict(cpu="synthetic", tools={}, flags=list(FLAGS), affinity=[0], python="synthetic",
               checked=digest(log.read_bytes()))
    for folder in control, runs:
        (folder / "environment.json").write_text(json.dumps(env))
    for seed in SEEDS:
        with (runs / f"times-{seed}.csv").open("x", newline="") as out:
            w = csv.writer(out, lineterminator="\n")
            w.writerow(COLUMNS)
            for key in schedule(seed):
                _, _, _, t, cc, b, _, _, name = key
                row = rows[t, cc, b, name]
                ns = dict(stock=1000, targeted=2001, root=2000, direct=2001)[name]
                w.writerow([*key, row["source"], row["object"], row["text"], 100, ns])


def check(root):
    orders()
    control, runs, report = (root / k for k in ("control", "runs", "report"))
    synthetic(control, runs)
    process(control, runs, report)
    for title, count in (("quartets", 384), ("overview", 32), ("cells", 96), ("orders", 64)):
        assert len(table(report / (title + ".csv"))) == count
    result = json.loads((report / "result.json").read_text())
    assert len(result) == 8
    for name, row in result.items():
        passes = name.endswith("-root")
        assert row["build"] == row["size"] == row["always_lower"] == passes
        assert row["worst_to_targeted"] == (2000 / 2001 if passes else 1)
        assert row["worst_to_stock"] == (2 if passes else 2.001)

    # One slow, oversize block can fail both local tests without moving the overall median.
    groups = validate(control, runs)
    for (task, cc, b, *_), group in groups.items():
        if (task, cc, b) == KEYS[0]:
            group["root"].update(text="151", unit_ns="3000")
    rows = list(quartets(groups))
    cells = list(medians(rows, ("task", "cc", "metric", "block", "seed"), 4))
    changed = decision(cells, list(summary(rows, groups)))
    bad = "-".join((*KEYS[0][:2], "root"))
    assert [k for k in changed if changed[k] != result[k]] == [bad]
    assert changed[bad]["build"] and not changed[bad]["size"] and not changed[bad]["always_lower"]

    path = runs / f"times-{SEEDS[1]}.csv"
    lines = path.read_text().splitlines(True)
    for altered in (lines[:-1], lines + lines[-1:], [lines[0], lines[2], lines[1], *lines[3:]]):
        path.write_text("".join(altered))
        reject(validate, control, runs)
    for field in ("source", "object", "text", "unit_ns", "emit_ns"):
        fields = lines[1].strip().split(",")
        fields[COLUMNS.index(field)] = "0" * 64 if field in ("source", "object") else "0"
        path.write_text(lines[0] + ",".join(fields) + "\n" + "".join(lines[2:]))
        reject(validate, control, runs)
    path.write_text("".join(lines))
    log = control / "checked.jsonl"
    data = log.read_text()
    log.write_text(data.replace(" ", "  ", 1))
    reject(checks, control)
    meta = control / "environment.json"
    env = json.loads(meta.read_text())
    def replace(rows, env):
        log.write_text("".join(json.dumps(r) + "\n" for r in rows))
        meta.write_text(json.dumps(dict(env, checked=digest(log.read_bytes()))))

    for name, field in (("stock", "source"), ("targeted", "source"), ("root", "exports"),
                        ("direct", "simulate"), ("root", "wide"), ("direct", "source")):
        rows = [json.loads(r) for r in data.splitlines()]
        for row in rows:
            if row["arm"] == name:
                row[field] = "0" * 64
                if name in ("root", "direct"):
                    break
        replace(rows, env)
        reject(checks, control)

    # In the previous build environment even a consistent change to a baseline object fails.
    rows = [json.loads(r) for r in data.splitlines()]
    for row in rows:
        if row["arm"] in ("stock", "targeted"):
            row.update(history()[row["task"], row["cc"], row["block"], row["arm"]])
    previous = metadata(PREVIOUS)
    replace(rows, previous)
    assert len(checks(control)) == 96
    rows[0]["object"] = "0" * 64
    replace(rows, previous)
    reject(checks, control)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with TemporaryDirectory() as work:
        check(Path(work))
    print("synthetic: eight orders, positions, directed neighbours, limits, corrupt rows and hashes OK")
