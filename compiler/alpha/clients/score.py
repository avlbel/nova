"""Visible per-session costs and correspondence between submissions and outcomes."""
import json
from pathlib import Path
from statistics import median

from send import seats

HERE = Path(__file__).resolve().parent


def read(name):
    return [json.loads(row) for row in (HERE / name).read_text().splitlines()]


def correct():
    cases = read("checked.jsonl")
    result = {}
    for case in cases:
        key = case["digest"]
        assert key not in result
        checks = case["checks"]
        if checks:
            assert len(checks) == 12
            for tool in ("python", "owner"):
                phases = [c for c in checks if c["backend"] == tool]
                assert len(phases) == 6 and len({c["c11"] for c in phases}) == 1
                assert {(p["cc"], p["san"], p["block"]) for p in phases} == {
                    ("gcc", False, 4096), ("gcc", True, 4096),
                    ("clang", False, 4096), ("clang", True, 4096),
                    ("gcc", False, 17), ("gcc", False, 1)}
        assert case["correct"] == (bool(checks) and all(isinstance(c["result"], int) for c in checks))
        result[key] = case["correct"]
    return result


def joined():
    actual = correct()
    sessions = read("observed.jsonl")
    assert [s["seat"] for s in sessions] == list(seats())
    requests = read("log.jsonl")
    assert {row["digest"] for row in requests if row["index"]} == set(actual)
    for s in sessions:
        rows = [r for r in requests if r["seat"] == s["seat"]]
        assert s["commands"] == len(rows) and rows[-1]["digest"] == s["final"]
        yield dict(s, first_ok=actual[rows[1]["digest"]], final_ok=actual[s["final"]])


def score():
    data = list(joined())
    for name in ("S", "U", "N", "all"):
        prices = {}
        for mode in ("example", "card"):
            group = [s for s in data if (name == "all" or s["task"] == name) and s["mode"] == mode]
            sums = {field: sum(s[field] for s in group) for field in
                    ("input", "output", "commands", "errors", "first_ok", "final_ok", "extra_in", "extra_out")}
            total = sums["input"] + sums["output"]
            n = sums["final_ok"]
            price = total / n if n else None
            prices[mode] = price
            print(name, mode, "sessions", len(group), "distinct", len(set(s["final"] for s in group)),
                  "total", total, "per_correct", price,
                  "interval_s", round(median(s["interval_ns"] for s in group) / 1e9, 3),
                  "command_ms", round(median(s["command_ns"] for s in group) / 1e6, 3), sums)
        if all(prices.values()):
            print(name, "reduction_pct", round(100 * (1 - prices["card"] / prices["example"]), 3))
    print("programs", len(set(s["final"] for s in data)), "runs",
          sum(r["result"] for case in read("checked.jsonl") for r in case["checks"]
              if isinstance(r["result"], int)))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    score()
