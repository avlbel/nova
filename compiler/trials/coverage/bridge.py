"""Private test adapter for the published weave tasks. No new Nova operations."""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from impact.recheck import review
from impact.returns.effects import Trap
from trials.tasks import render
from trials.weave import case, oracle

# The harness supplies both definitions. Only the single arithmetic expression
# inside rule is edited by a participant. Appending preserves existing sites.
BAND = {"A": (256, 316), "B": (512, 596)}
GUARD = "check_band"


def pair(m, form, expr):
    lo, stop = BAND[m]
    guard = f"""let value = rule(x)
if value < {lo} {{ return 0 }}
if value >= {stop} {{ return 0 }}
return 1"""
    before = case.module(m, form, case.DATA[m][0]) + render({GUARD: "return 1"})
    after = case.module(m, form, expr) + render({GUARD: guard})
    return before.encode(), after.encode()


def request(m, *, audit=False):
    jobs = case.contract(m)["checks"]
    for row in jobs:
        if row["entry"] == case.SPECIAL[m][1]:
            row["hi"] = 8191
    jobs.append(dict(entry=GUARD, lo=0, hi=4095))
    if audit:
        # Inspect raw observations. These extra jobs are deliberately different
        # on the old and new programs, so cannot serve as acceptance criteria.
        assert jobs[0]["entry"] == "tier"
        jobs[0]["hi"] = 4095
        jobs.append(dict(entry="rule", lo=0, hi=4095))
    return dict(checks=jobs)


def run(raw, m, *, audit=False, execute=False):
    seen = {}
    code, report = review.evaluate(raw, request(m, audit=audit), run=execute,
                                   full=audit and execute, observations=seen)
    assert code in (0, 1), report
    if audit and execute:
        assert code == 1, "audit expects changed rule and tier"
    if not execute:
        assert code == 0 and report["status"] == "plan"
        assert report["entries"][GUARD]["action"] == "repeat"
    else:
        assert set(seen) == {row["entry"] for row in request(m, audit=audit)["checks"]}
    return code, report, seen


def compare(m, detail, seen):
    """Cross-check a separate full replay with the earlier Python oracle."""
    wrong = {}
    old, wanted = oracle.expected(m, original=True), oracle.expected(m)
    for name in [*wanted, GUARD]:
        before, after = seen[name]
        key = "in_band" if name == GUARD else name
        expected = [1] * 4096 if name == GUARD else wanted[name]
        assert before == (expected if name == GUARD else old[name]), name
        for x, (a, b) in enumerate(zip(after, expected, strict=True)):
            assert type(a) is int or (name == "risk" and x == 0 and a == Trap("zero divisor", "11:8"))
            if a != b:
                if name == GUARD:
                    assert a == 0 and b == 1
                    a, b = False, True
                item = wrong.setdefault(key, dict(count=0, first=dict(x=x, got=a, wanted=b)))
                item["count"] += 1
    assert wrong == detail["errors"], (m, detail["source"], wrong)
    failures = {k for k in wrong if k in [*case.KEYS[m], "risk"]}
    late = case.SPECIAL[m][1]
    one = seen["tier"][0][0] == 0 and seen["tier"][1][0] == oracle.START[m] // 128
    extended = one and not failures
    actual = dict(short=one and all(k == late and wrong[k]["first"]["x"] >= 4096 for k in failures),
                  extended=extended, tier=extended and "tier" not in wrong,
                  bounded=extended and "in_band" not in wrong, oracle=not wrong)
    assert actual == detail["pass"]


def example(m, form, detail, execute):
    raw = pair(m, form, detail["source"])
    code, report, seen = run(raw, m, execute=execute)
    _, _, complete = run(raw, m, audit=True, execute=execute)
    if not execute:
        return
    compare(m, detail, complete)
    for name, (old, new) in seen.items():
        a, b = complete[name]
        assert old == a[:len(old)] and new == b[:len(new)]
    assert (code == 0) == detail["pass"]["bounded"] == detail["pass"]["oracle"]
    assert seen["tier"] == ([0], [oracle.START[m] // 128])
    expected = {GUARD if name == "in_band" else name: err for name, err in detail["errors"].items()
                if name not in ("rule", "tier")}
    violations = {row["entry"]: row for row in report["checks"] if row["status"] == "violation"}
    assert set(violations) == set(expected)
    for name, row in violations.items():
        assert row["other_count"] == expected[name]["count"]
        assert row["examples"][0]["x"] == str(expected[name]["first"]["x"])


def controls(m, form):
    fixed = oracle.FIXED[m]
    before, after = pair(m, form, fixed)
    yield "shift", (before, b"\n" + after)
    yield "trap", pair(m, form, fixed + " + 0 / (1 - x / 4095)")


def check_control(m, label, seen):
    a, b = seen["risk"]
    assert a[0] == Trap("zero divisor", "11:8")
    assert b[0] == Trap("zero divisor", "12:8" if label == "shift" else "11:8")
    if label == "trap":
        bad = seen[GUARD][1]
        assert bad[:-1] == [1] * 4095
        assert bad[-1] == Trap("zero divisor", {"A": "2:35", "B": "2:45"}[m])
    else:
        assert label == "shift" and seen[GUARD][1] == [1] * 4096


def tables():
    return json.loads((HERE / "cases.json").read_text(encoding="utf-8"))


def main(execute):
    data = tables()
    assert [t["module"] for t in data] == ["A", "B"]
    for table in data:
        m = table["module"]
        assert BAND[m] == (table["start"], table["start"] + table["period"])
        examples = table["examples"]
        assert set(examples) == {"minimum", "draft", "shifted_low", "shifted_high",
                                 "nonminimal", "wrong_class", "visible_only", "deep_only",
                                 "late_only", "late_and_deep"}
        for form in case.FORMS:
            for detail in examples.values():
                example(m, form, detail, execute)
            if execute:
                for label, raw in controls(m, form):
                    code, _, seen = run(raw, m, execute=True)
                    assert code == 1
                    check_control(m, label, seen)
            print(m, form, len(examples), "verified with controls" if execute else "planned")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="compile and run trusted fixtures")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions enabled")
    main(args.run)
