"""A11. Per-accepted-repair cost including all calls, reads and failed edits."""
import json
from statistics import median

from records import entries, stopped
from task import MODES, ROOT, apply, digest, seats
from prepare import source, goal, minimal
from truth import MATRIX


def load(name):
    return [json.loads(row) for row in (ROOT / name).read_text().splitlines()]


def correct():
    results = {}
    for entry in load("checked.jsonl"):
        task = entry["task"]
        assert entry["module"] == digest(goal(task)) and task not in results
        assert [row[:5] for row in entry["checks"]] == [
            [backend, *case] for backend in ("A4", "A3") for case in MATRIX]
        assert all(len({row[5] for row in entry["checks"] if row[0] == tool}) == 1
                   for tool in ("A3", "A4"))
        results[task] = entry["elf"]
    assert set(results) == {"N", "W"}
    return results


def joined():
    targets = correct()
    for row, (s, logs) in zip(load("observed.jsonl"), entries().items(), strict=True):
        task, rep, mode = seats()[s]
        assert [row[k] for k in ("seat", "task", "rep", "mode")] == [s, task, rep, mode]
        assert row["ns"] == (logs[-1]["end"] if logs else None)
        assert [line[0] for line in row["calls"]] == [e["op"] for e in logs]
        assert row["incoming"] == row["prompt"] + sum(x[1] for x in row["calls"])
        assert row["outgoing"] == (0 if s in stopped() else 2) + sum(x[2] for x in row["calls"])
        src = source(task)
        edits = iter(row["attempts"])
        verified = []
        ops = []
        for e in logs:
            op = e["op"]
            ops.append(op)
            if op == "put":
                new = apply(src, e["edit"])
                if new is not None and len(new) <= 131072:
                    src = new
                edit = next(edits)
                assert edit["module"] == e["module"]
                verified.append(edit["accepted"] and minimal(task, src))
            assert digest(src) == e["module"]
        assert not list(edits)
        valid = bool(verified) and s not in stopped()
        yield dict(row, first_ok=valid and verified[0], final_ok=valid and verified[-1],
                   final=digest(src), elf=targets[task] if valid and verified[-1] else None,
                   stopped=s in stopped(), all_reads=ops.count("all"), bodies=ops.count("body"),
                   edits=len(verified), commands=len(ops),
                   active=sum(e["end"]-e["start"] for e in logs))


def price(rows, passed):
    cost = sum(x["incoming"] + x["outgoing"] for x in rows)
    n = sum(passed(x) for x in rows)
    return cost, n, cost/n if n else None


def report():
    data = list(joined())
    passes = not stopped()
    print("task mode n first final input output total per_correct commands edits body all "
          "no_reads median_elapsed_s median_terminal_ms")
    for task in ("N", "W", "all"):
        stats = {}
        for mode in MODES:
            group = [r for r in data if r["mode"] == mode and task in ("all", r["task"])]
            total, n, unit = price(group, lambda x: x["final_ok"])
            first = sum(x["first_ok"] for x in group)
            stats[mode] = first, n, unit
            assert len(group) == (12 if task == "all" else 6)
            print(task, mode, len(group), first, n, sum(x["incoming"] for x in group),
                  sum(x["outgoing"] for x in group), total, f"{unit:.2f}" if n else "-",
                  *(sum(x[k] for x in group) for k in ("commands", "edits", "bodies", "all_reads")),
                  sum(x["bodies"] + x["all_reads"] == 0 for x in group),
                  round(median(x["ns"] or 0 for x in group)/1e9, 3),
                  round(median(x["active"] for x in group)/1e6, 3))
        first, final, cost = stats["hint"]
        for base in ("body", "move"):
            f0, n0, c0 = stats[base]
            delta = 100*(1-cost/c0) if cost and c0 else None
            print(task, "hint savings vs", base, f"{delta:.2f}%" if delta is not None else "-")
            if base == "body" and task != "all":
                passes &= delta is not None and delta >= 5 and first >= f0 and final >= n0
    print("follow_up", passes)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    report()
