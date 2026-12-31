"""A11.2. Charge the function in the initial response, keep any extra reads."""
import json
from statistics import median

from visible import BASE, ROOT, entries, seats
from task import apply, digest
from prepare import goal, minimal, source
from prices import correct, load, price
from runtime import BASES, KINDS, LABEL, SEEDS, assigned, verify

ARMS = ("body", "hint")


def joined():
    targets = correct()
    rows = load(BASE / "observed.jsonl")
    assert [r["tool"] for r in rows[-2:]] == ["context.py", "visible.py"]
    cards = (BASE / "preflight.txt").read_text().splitlines()
    for row, (s, logs), card in zip(rows[:-2], entries().items(), cards, strict=True):
        task, rep, mode = seats()[s]
        assert [row[k] for k in ("seat", "task", "rep", "mode")] == [s, task, rep, mode]
        assert card.split()[:5] == [s, task, str(rep), mode, logs[0]["reply"]]
        assert row["ns"] == logs[-1]["end"] and logs[-1]["done"]
        assert not any(e["done"] for e in logs[:-1])
        ops = [e["op"] for e in logs]
        assert ops == [line[0] for line in row["calls"]]
        assert 0 < row["initial"] < row["calls"][0][1]
        assert row["incoming"] == 85 + sum(x[1] for x in row["calls"])
        assert row["outgoing"] == 2 + sum(x[2] for x in row["calls"])
        src = source(task)
        edits = iter(row["attempts"])
        verified = []
        offsets = 0
        for e in logs:
            if e["op"] == "put":
                new = apply(src, e["edit"])
                if new is not None and len(new) <= 131072:
                    src = new
                edit = next(edits)
                assert edit["module"] == e["module"]
                verified.append(edit["accepted"] and minimal(task, src))
                offsets += isinstance(json.loads(e["edit"])[0], list)
            assert digest(src) == e["module"]
        assert not list(edits)
        valid = bool(verified) and verified[-1]
        yield dict(row, first_ok=bool(verified) and verified[0], final_ok=valid,
                   elf=targets[task] if valid else None, all_reads=ops.count("all"),
                   bodies=ops.count("body"), edits=len(verified), offsets=offsets,
                   commands=len(ops), extra=sum(i+o for op, i, o in row["calls"]
                                                if op in ("body", "all")),
                   active=sum(e["end"]-e["start"] for e in logs))


def report(data):
    passes = True
    print("task mode n first final input output total per_correct commands edits body all "
          "text offsets initial extra minus_extra median_elapsed_s median_terminal_ms")
    for task in ("N", "W", "all"):
        stats = {}
        for mode in ARMS:
            group = [r for r in data if r["mode"] == mode and task in ("all", r["task"])]
            total, n, unit = price(group, lambda x: x["final_ok"])
            first = sum(x["first_ok"] for x in group)
            stats[mode] = first, n, unit
            assert len(group) == (12 if task == "all" else 6)
            extra = sum(r["extra"] for r in group)
            print(task, mode, len(group), first, n, sum(x["incoming"] for x in group),
                  sum(x["outgoing"] for x in group), total, f"{unit:.2f}" if n else "-",
                  *(sum(x[k] for x in group) for k in ("commands", "edits", "bodies", "all_reads")),
                  sum(r["edits"]-r["offsets"] for r in group), sum(r["offsets"] for r in group),
                  sum(r["initial"] for r in group), extra, (total-extra)/n if n else "-",
                  round(median(x["ns"] for x in group)/1e9, 3),
                  round(median(x["active"] for x in group)/1e6, 3))
        first, final, cost = stats["hint"]
        f0, n0, c0 = stats["body"]
        delta = 100*(1-cost/c0) if cost and c0 else None
        print(task, "hint savings vs body", f"{delta:.2f}%" if delta is not None else "-")
        if task != "all":
            passes &= delta is not None and delta >= 5 and first >= f0 and final >= n0
    print("follow_up", passes)


def runtime(data):
    hashes = assigned()
    extra = json.loads((ROOT / "results/machine.json").read_text())["extra"]
    assert extra["modules"] == {k: digest(goal(k)) for k in correct()}
    _, stats = verify(ROOT/"results", hashes, SEEDS)
    controls = [g for g in stats if g["control"]]
    failed = sum(not .95 <= g["ratio"] <= 1.05 for g in controls)
    print("A11 reused", "controls", len(controls), "failures", failed,
          "descriptive only" if failed else "see gates")
    results = {}
    for task in ("N", "W"):
        test = [g for g in stats if g["task"] == task and g["variant"] == LABEL]
        assert len(test) == len(BASES)*len(KINDS)*len(SEEDS)
        peak = max(max(g["warm_rss"], g["b_rss"]) for g in test)
        worst = [max(g["ratio"] for g in test if g["base"] == base) for base in BASES]
        results[task] = peak, worst
        print(task, LABEL, peak, *(round(x, 6) for x in worst))
    for threshold in (1.10, 1.25, 1.50):
        for both in (False, True):
            def passed(row):
                task = row["task"]
                if not row["final_ok"]:
                    return False
                assert hashes[task, LABEL] == row["elf"]
                peak, worst = results[task]
                return peak <= 32768 and (max(worst) if both else worst[0]) <= threshold
            for mode in ARMS:
                group = [r for r in data if r["mode"] == mode]
                print(threshold, "both" if both else "byte", mode, *price(group, passed),
                      ",".join(r["seat"] for r in group if passed(r)) or "-")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    rows = list(joined())
    report(rows)
    runtime(rows)
