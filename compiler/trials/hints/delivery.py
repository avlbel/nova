"""Descriptive audit of replies, keeping the recorded commands and decisions fixed."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.why.explain import explain
from trials.hints.case import ARMS, SEATS, module, digest
from trials.hints.play import hint, token_counter
from trials.hints.score import tables, sessions


def audit(verify=False):
    costs, grades = tables()
    logs, _ = sessions()
    encode = token_counter() if verify else None
    for arm in ARMS:
        delivered = 0
        for position in range(2):
            changed = empty = witness = advice = expense = omitted = 0
            for s, (_, order, group) in SEATS.items():
                if group != arm:
                    continue
                m = order[position]
                first = grades[s, m, "first"][0]
                changed += first != grades[s, m, "final"][0]
                checks = explain(module(m, first), "rule")["checks"]
                empty += not checks
                witness += any(r["evidence"] == "witness" for r in checks)
                if arm == "tests":
                    continue
                report = hint(m, first)
                advice += "Если " in report
                (event,) = [e for e in logs[s] if e["module"] == m and e["feedback"]]
                if arm == "auto":
                    assert event["sha256"] == digest("ok\n" + report + "\n")
                    baseline = encode("ok\n") if verify else 2
                    count = event["tokens"] - baseline
                    if verify:
                        assert event["tokens"] == encode("ok\n" + report + "\n")
                else:
                    assert event["sha256"] == digest(report + "\n")
                    count = event["tokens"] + (encode("why") if verify else 1)
                    if verify:
                        assert event["tokens"] == encode(report + "\n")
                expense += count
                if not checks:
                    omitted += count
            delivered += expense
            yield dict(
                arm=arm,
                position=position + 1,
                changed=changed,
                zero_checks=empty,
                witness=witness,
                projections_delivered=advice,
                feedback_tokens=expense,
                feedback_on_empty=omitted,
            )
        assert delivered == sum(int(c["feedback"]) for c in costs if c["arm"] == arm)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    for row in audit(args.verify):
        print(row)
