"""Separate acceptance by the compiler from the two required outputs."""
from collections import Counter
import json
from statistics import median

from protocol import ROOT, ledger, stopped
from oracle import ARMS, MATRIX, apply, digest, goal, seats, source


def load(file):
    return [json.loads(row) for row in (ROOT / file).read_text().splitlines()]


def check():
    stats, *checks = load("checked.jsonl")
    assert stats == {"different": 356, "total": 358}
    assert [r["task"] for r in checks] == ["D", "T", "invalid"]
    for row in checks:
        target = row["task"]
        bad = target == "invalid"
        src = goal("D").replace(b"dst.push(10)", b"dst.push(256)") if bad else goal(target)
        assert row["module"] == digest(src)
        assert [x[:4] for x in row["checks"]] == [[kit, cc, san, 4 if bad else 358]
                                                   for kit in ("A4", "A3") for cc, san in MATRIX]
        for k in ("A3", "A4"):
            assert len({x[4] for x in row["checks"] if x[0] == k}) == 1
    limits = load("limits.jsonl")
    cases = {(x["task"], x["cc"], x["kit"], x["input"]) for x in limits}
    assert len(limits) == len(cases) == 16
    assert cases == {(t, c, k, i) for t in "DT" for c in ("gcc", "clang")
                     for k in ("A3", "A4") for i in ("text", "binary")}
    assert all(0 < x["ns"] < 30_000_000_000 and 0 < x["rss"] <= 32768 for x in limits)
    assert all(13*1024 <= x["sensor"][1]-x["sensor"][0] <= 17*1024 for x in limits)
    for t, c, k, _ in cases:
        assert len({x["elf"] for x in limits if (x["task"], x["cc"], x["kit"]) == (t,c,k)}) == 1
    return max(x["rss"] for x in limits)


def joined():
    rows = load("observed.jsonl")
    assert [x["tool"] for x in rows[-7:-2]] == [
        "route.nova", "../fix/task.py", "order.py", "protocol.py", "oracle.py"]
    cards = (ROOT / "preflight.txt").read_text().splitlines()
    for r, (s, logs), card in zip(rows[:-7], ledger.entries().items(), cards, strict=True):
        task, i, mode = seats()[s]
        assert [r[k] for k in ("seat", "task", "rep", "mode")] == [s, task, i, mode]
        assert card.split()[:4] == [s, task, str(i), mode]
        assert not logs or card.split()[4] == logs[0]["reply"]
        assert card.split()[5] == digest(goal(task))
        assert r["ns"] == (logs[-1]["end"] if logs else None)
        assert [x[0] for x in r["calls"]] == [e["op"] for e in logs]
        assert r["incoming"] == r["prompt"] + sum(x[1] for x in r["calls"])
        assert r["outgoing"] == (0 if s in stopped() else 2) + sum(x[2] for x in r["calls"])
        src = source()
        outcomes, styles = [], Counter()
        edits = iter(r["attempts"])
        for n, e in enumerate(logs):
            assert e["op"] == ("put" if n else "start")
            if n:
                edit = next(edits)
                new = apply(src, e["edit"])
                if new is not None and len(new) <= 131072:
                    src = new
                    offsets = isinstance(json.loads(e["edit"])[0], list)
                    styles["offset" if offsets else "text"] += 1
                else:
                    styles["bad"] += 1
                assert edit["module"] == digest(src)
                outcomes.append((edit["accepted"], edit["accepted"] and src == goal(task)))
            assert digest(src) == e["module"]
        assert not list(edits)
        valid = bool(outcomes) and s not in stopped()
        yield dict(r, first_accept=valid and outcomes[0][0], first_ok=valid and outcomes[0][1],
                   accepted=valid and outcomes[-1][0], final_ok=valid and outcomes[-1][1],
                   target=next((k for k in "DT" if goal(k) == src), "-"), styles=styles,
                   active=sum(e["end"]-e["start"] for e in logs))


def price(group):
    total = sum(x["incoming"] + x["outgoing"] for x in group)
    n = sum(x["final_ok"] for x in group)
    return total, n, total / n if n else None


def report(rows):
    print("peak KiB", check(), "stopped", len(stopped()))
    print("task mode n accept1 accept first final D T commands text offset bad input output total "
          "per_correct elapsed_s terminal_ms")
    passes = not stopped()
    for name in ("D", "T", "all"):
        stats = {}
        for mode in ARMS:
            g = [x for x in rows if x["mode"] == mode and name in (x["task"], "all")]
            assert len(g) == (12 if name == "all" else 6)
            total, n, unit = price(g)
            first = sum(x["first_ok"] for x in g)
            stats[mode] = first, n, unit
            print(name, mode, len(g), sum(x["first_accept"] for x in g),
                  sum(x["accepted"] for x in g), first, n,
                  *(sum(x["target"] == k for x in g) for k in "DT"),
                  sum(len(x["calls"]) for x in g),
                  *(sum(x["styles"][k] for x in g) for k in ("text", "offset", "bad")),
                  sum(x["incoming"] for x in g), sum(x["outgoing"] for x in g), total,
                  f"{unit:.2f}" if n else "-", round(median(x["ns"] or 0 for x in g)/1e9, 3),
                  round(median(x["active"] for x in g)/1e6, 3))
        f0, n0, base = stats["body"]
        f, n, cost = stats["hint"]
        delta = 100*(1-cost/base) if base and cost else None
        print(name, "hint savings", f"{delta:.2f}%" if delta is not None else "-")
        if name != "all":
            passes &= delta is not None and delta >= 5 and f >= f0 and n >= n0
    print("advantage", passes)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    report(list(joined()))
