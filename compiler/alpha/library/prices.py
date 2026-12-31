"""Join on both task and the complete module, keeping every unsuccessful seat."""
import json
from statistics import median
import sys

from play import ROOT, seats
from ledger import read, verified, stopped
from hidden import entries, MATRIX


def load(name):
    return [json.loads(row) for row in (ROOT / name).read_text().splitlines()]


def correct():
    expected = entries()
    result = {}
    for entry in load("checked.jsonl"):
        ident = entry["task"], entry["module"]
        assert ident not in result and expected[ident]["file"] == entry["file"]
        tests = entry["checks"]
        assert entry["accepted"] == expected[ident]["answer"].startswith("Принято.")
        if not entry["accepted"]:
            assert not tests and not entry["correct"]
        elif "failure" not in entry:
            assert len(tests) == 2 * len(MATRIX)
            for tag in ("A3", "A4"):
                group = [c for c in tests if c["backend"] == tag]
                assert len(group) == len(MATRIX) and len({c["c11"] for c in group}) == 1
                for c, (cc, san, block, n) in zip(group, MATRIX, strict=True):
                    assert (c["cc"], c["san"], c["block"]) == (cc, san, block)
                    assert c["result"] == n or isinstance(c["result"], dict)
            assert len(entry["elf"]) == 64
            assert entry["correct"] == all(isinstance(c["result"], int) for c in tests)
        else:
            assert not entry["correct"]
        result[ident] = entry
    assert set(result) == set(expected)
    return result


def calls(row):
    if not row["use"] or not row["answer"].startswith("Принято."):
        return 0
    sys.path.insert(0, str(ROOT.parents[1]))
    from syntax01 import Parser
    from diagnostics01 import all_nodes
    funcs = Parser(read(row).decode()).parse().functions
    return sum(x.op == "call" and x.args[0].op == "id" and x.args[0].args[0] == "decimal"
               for _, _, _, body in funcs.values() for x in all_nodes(body))


def joined():
    actual = correct()
    sessions = load("observed.jsonl")
    extras = json.loads((ROOT / "extra.json").read_text())
    interrupted = stopped()
    for item, (seat, rows) in zip(sessions, verified(), strict=True):
        task, rep, mode = seats()[seat]
        assert (item["seat"], item["task"], item["rep"], item["mode"]) == (seat, task, rep, mode)
        assert [item["extra_in"], item["extra_out"]] == extras.get(seat, [0, 0])
        assert item["commands"] == len(rows)
        assert item["errors"] == sum(not row["answer"].startswith("Принято.") for row in rows[1:])
        assert item["stopped"] == (seat in interrupted)
        assert item["first"] == (rows[1]["module"] if len(rows) > 1 else None)
        assert item["final"] == (rows[-1]["module"] if len(rows) > 1 else None)
        assert item["use"] == (rows[-1]["use"] if rows else False)
        assert item["command_ns"] == sum(r["end"]-r["start"] for r in rows)
        assert item["interval_ns"] == (rows[-1]["end"] if rows else 0)
        assert item["input"] > item["card"] >= 0 and item["output"] >= 0
        if seat in interrupted:
            yield dict(item, first_ok=False, final_ok=False, elf=None, calls=0)
            continue
        target = actual[task, item["final"]]
        yield dict(item, first_ok=actual[task, item["first"]]["correct"],
                   final_ok=target["correct"], elf=target.get("elf"), calls=calls(rows[-1]))


def price(rows, passed):
    attempts = sum(r["input"] + r["output"] for r in rows)
    n = sum(passed(r) for r in rows)
    return attempts, n, attempts / n if n else None


def report():
    data = list(joined())
    passes = not stopped()
    for task in ("N", "W", "all"):
        costs = []
        for mode in ("hand", "library"):
            rows = [r for r in data if r["mode"] == mode and (task == "all" or r["task"] == task)]
            total, n, unit = price(rows, lambda r: r["final_ok"])
            first = sum(r["first_ok"] for r in rows)
            costs.append((first, n, unit))
            print(task, mode, "seats", len(rows), "first", first, "last", n,
                  "unique", len({(r["task"], r["final"]) for r in rows if r["final"]}),
                  "attached", sum(r["use"] for r in rows),
                  "callers", sum(bool(r["calls"]) for r in rows),
                  "all_calls", sum(r["calls"] for r in rows),
                  "errors", sum(r["errors"] for r in rows))
            print("totals", *(f"{k}={sum(r[k] for r in rows)}"
                               for k in ("input", "output", "card", "commands", "extra_in", "extra_out")),
                  "cost", total, "per_correct", unit)
            print("median_ms", *(round(median(r[k] for r in rows)/1e6, 3)
                                 for k in ("command_ns", "interval_ns")))
        a, b = costs
        saving = 1 - b[2]/a[2] if a[2] and b[2] else None
        ok = b[0] >= a[0] and b[1] >= a[1] and saving is not None
        print(task, "percent", round(100*saving, 4) if saving is not None else None,
              "3%", ok and saving >= .03, "10%", ok and saving >= .10)
        passes &= ok and saving >= .03
    print("cost criterion", passes)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    report()
