"""Reissue actual commands, evaluate both attempts and check exact package reuse."""
from argparse import ArgumentParser
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
from unittest.mock import patch as override

from live import COMMAND, DENIED, FORMS, HERE, Session, instruction, schedule
from live_seal import verify_live
from revision import BLOCKS, correct, factors, patch, role, runpacks
from task_cli import read_log
from seal import JUDGE, serialize
import measure
import pricing

ARCHIVE = HERE / "live"


def extract(folder, kit=None, saved=None):
    verify_live()
    if kit:
        runpacks.native.checked_kit(kit)
    else:
        assert saved is not None
    assert {p.stem for p in (folder / "logs").glob("*.jsonl")} == set(schedule())

    @lru_cache(maxsize=None)
    def judge(task, i, text):
        result = JUDGE.grade(kit, task, i, text)
        assert JUDGE.grade(kit, task, i, text, True) == result
        return result

    records = []
    packages = json.loads((HERE / "programs.json").read_text())
    for seat, (group, order, form) in schedule().items():
        session = Session(seat)
        last = 0
        for seq, event in enumerate(read_log(folder / "logs", seat)):
            phase, k, previous = session.phase, session.index, session.first
            assert k < 2 and last <= event["start"] < event["end"] and event["index"] == seq
            task = order[k]
            i = role(group, task)[0]
            args, reply = event["args"], event["text"]
            last = event["end"]

            def check(text):
                if kit:
                    return JUDGE.single(kit, text)
                result = saved[len(records)]["first"]["grade"]
                if result["status"] == "rejected":
                    assert json.loads(reply) == result["diagnostic"]
                    return reply
                return "0"

            assert session.send(args, check) == reply, (seat, seq)
            if reply == DENIED or phase not in ("first", "final") or args[0] != phase:
                continue
            expr = previous if args == ["final", "same"] else args[1]
            text = patch(group, task, expr)
            grade = judge(task, i, text) if kit else saved[len(records)][phase]["grade"]
            idx = None
            if grade["status"] == "ok":
                assert grade["index"] == 8938
                package = correct(task)
                package[i] = text
                if package in packages[task]:
                    idx = packages[task].index(package)
            attempt = dict(expr=expr, grade=grade, program=idx)
            if phase == "first":
                assert (reply == "0") == (grade["status"] != "rejected")
                stale, shift = factors(group, task)
                record = dict(seat=seat, group=group, order=order, form=form, task=task,
                              library=i, stale=stale, shift=shift, first=attempt)
            else:
                record["final"] = attempt
                records.append(record)
        assert (session.phase, session.index) == ("card", 2), seat
    assert len(records) == 32
    return records


def report(folder, records):
    unknown = [(r["seat"], r["task"], p) for r in records for p in ("first", "final")
               if r[p]["grade"]["status"] == "ok" and r[p]["program"] is None]
    print("unmeasured", unknown)
    scores = None if unknown else measure.results()
    with override.multiple(pricing, HERE=folder, COMMAND=COMMAND, FORMS=FORMS,
                           instruction=instruction, schedule=schedule):
        pricing.report(records, scores)
        fees = {s: pricing.expenses(s)[0] for s in schedule()}
    for record in records:
        fees[record["seat"]].update(pricing.units(record, scores))
    for gate in (("ok",) if scores is None else ("ok", "base", "all")):
        for subset in ("all", "ER", "RE", *BLOCKS):
            rows = [sum((fees[s] for s, (b, order, f) in schedule().items()
                         if f == mode and (subset in ("all", order) or
                                          (isinstance(subset, int) and subset != b))), Counter())
                    for mode in FORMS]
            n, m = (r["final_" + gate] for r in rows)
            a, b = (r["tokens"] for r in rows)
            print("saving", gate, subset, n, m, (1 - b * n / (a * m)) if n and m else None)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--kit", type=Path)
    p.add_argument("--new", type=Path, help="directory with new logs/ and no answers.json")
    args = p.parse_args()
    if not __debug__ or (args.new and not args.kit):
        p.error("keep assertions, pair --new with --kit")
    folder = args.new or ARCHIVE
    answers = folder / "answers.json"
    saved = None if args.new else json.loads(answers.read_text())
    rows = extract(folder, args.kit.resolve() if args.kit else None, saved)
    if args.new:
        with answers.open("x") as out:
            out.write(serialize(rows))
    else:
        assert rows == saved
    report(folder, rows)
