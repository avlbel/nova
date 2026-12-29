"""Replay all 205 actions on each transport. No new model calls or native timings."""
from argparse import ArgumentParser
from collections import Counter
import contextlib
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import shlex

from revision import BLOCKS, COMMAND, FORMS, HERE, INTRO, MARK, TASK, patch, reader, schedule, versions
from task_cli import DONE, instruction, position, read_log
import measure
import pricing
import replay
from snapshot_client import Client, Document, FULL, rcs

MODES = ("full", "keep", "miss", "evict", "lost", "changed")
GATES = ("ok", "base", "all")
GUIDE = ("Вызовите update. FULL содержит весь C, RCS меняет показанный A. "
         "При смене версии запись отклоняется.")
RETRY = "запись отклонена, прочитайте цель заново"
FIELDS = ("mode seat source order group task index command format "
          "input output reply_bytes retained args_hash reply_hash "
          "first_ok first_base first_all final_ok final_base final_all refused").split()


def foreign(target):
    changed = target.replace(b"limit%65519", b"limit%65516")
    assert len(changed) == len(target) and changed != target
    return changed


def transform(raw, expr):
    assert raw.count(MARK.encode()) == 1
    return raw.replace(MARK.encode(), expr.encode())


COUNTS = FIELDS[FIELDS.index("first_ok"):]


def execute(mode, seat, answers, programs, scores):
    group, order, form = schedule()[seat]
    previous = []
    client = Client()
    rows = []

    def log(i, task, args, reply, fmt="", counts=None):
        command = shlex.join([*COMMAND.split(), seat, *args])
        if i == -1:
            command = ""
        elif args == ["done"]:
            command = "готово"
        rows.append(dict(mode=mode, seat=seat, source=form, order=order, group=group, task=task,
                         index=i, command=args[0], format=fmt,
                         input=reader.tokens(reply), output=reader.tokens(command),
                         reply_bytes=len(reply.encode()) if i >= 0 else 0, retained=client.retained(),
                         args_hash=sha256(command.encode()).hexdigest(),
                         reply_hash=sha256(reply.encode()).hexdigest(),
                         **{k: (counts or {}).get(k, 0) for k in COUNTS}))

    log(-1, "-", ["prompt"], instruction(seat))
    for i, event in enumerate(read_log(HERE / "logs", seat)):
        phase, k, trial = position(previous)
        task = order[k]
        row = answers[seat, task]
        key = seat, task
        a, b, c = (s.encode() for s in versions(group, task))
        args = event["args"]
        action = args[0]
        fmt, counts = "", Counter()
        if action == "card":
            assert phase == "card" and not client.retained()
            doc = Document(a)
            if mode == "miss":
                old = doc.read().data
            else:
                old = client.card(key, doc)
            assert old == a
            reply = "\n".join((INTRO, GUIDE, "", old.decode()))
            doc.publish(b)
        elif action == "update":
            assert phase == "update" and doc.read().data == b
            if form == "seen":
                assert args[1:] == [sha256(a).hexdigest()]
                args = ["update"]
            assert args == ["update"]
            if mode == "evict":
                client.evict()
            doc.publish(c)
            body = client.update(key, doc, delta=mode != "full")
            if body.startswith(FULL):
                fmt = "full"
                assert body == FULL + c
            else:
                fmt = "delta"
                assert body.startswith(rcs.NOTE)
                assert rcs._restore(a, body[len(rcs.NOTE):], len(c)) == c
            reply = TASK + "\n\n" + body.decode()
        elif action == "new":
            # A requested reread still costs the whole reply, even after a hit.
            full = client.update(key, doc, delta=False)
            assert full == FULL + c
            reply = c.decode()
            assert reply == event["text"]
        elif action in ("first", "final"):
            assert action == phase
            expr = row[phase]["expr"]
            attempt = row[phase]
            assert attempt["grade"]["status"] == "ok" and attempt["grade"]["index"] == 8938
            if phase == "first":
                assert args[1:] == [expr]
                issued = client.stage(key, doc, lambda raw: transform(raw, expr))
                reply = event["text"]
                assert reply == "0"
            else:
                assert args == ["final", "same"] and expr == trial
                if mode == "changed":
                    doc.publish(foreign(c))
                if mode == "lost":
                    client.evict()
                written = client.commit(key, doc)
                assert written == (mode not in ("changed", "lost"))
                expected = issued if written else foreign(c) if mode == "changed" else c
                assert not client.commit(key, doc) and doc.read().data == expected
                counts["refused"] = int(not written)
                reply = DONE if written else RETRY
            # Reuse an old grade only for the exact submitted package.
            package = programs[task][attempt["program"]]
            assert issued == patch(group, task, expr).encode() == package[row["library"]].encode()
            if phase == "first" or written:
                values = pricing.units(row, scores)
                for gate in GATES:
                    label = phase + "_" + gate
                    counts[label] = values[label]
        else:
            raise AssertionError((seat, args))
        log(i, task, args, reply + "\n", fmt, counts)
        previous.append(event)
    assert position(previous) == ("card", 2, None)
    log(len(previous), "-", ["done"], "")
    return rows


def total(rows):
    items = list(rows)
    out = Counter()
    for entry in items:
        for field in ("input", "output", "reply_bytes", *COUNTS):
            out[field] += entry[field]
        out["peak"] = max(out["peak"], entry["retained"])
        out["calls"] += entry["command"] not in ("prompt", "done")
        out["new"] += entry["command"] == "new"
        out["deltas"] += entry["format"] == "delta"
    out["tokens"] = out["input"] + out["output"]
    return out


def price(row, gate):
    label = "final_" + gate
    return row["tokens"] / row[label] if row[label] else None


def report(rows, details=False):
    for mode in MODES:
        t = total(rows[mode])
        assert t["calls"] == 205 and t["new"] == 13
        assert t["first_ok"] == t["first_base"] == 48 and t["first_all"] == 3
        assert t["final_ok"] + t["refused"] == 48
        if mode in ("full", "miss", "evict"):
            assert not t["deltas"]
        print(mode, dict(t), [price(t, gate) for gate in GATES])
    for name in ("miss", "evict"):
        for left, right in zip(rows["full"], rows[name], strict=True):
            for field in FIELDS:
                if field not in ("mode", "retained"):
                    assert left[field] == right[field], field
    for gate in GATES:
        passed = True
        margins = []
        for subset in ("all", "ER", "RE", *BLOCKS, *FORMS):
            def keep(item):
                if isinstance(subset, int):
                    return item["group"] != subset
                return subset in ("all", item["source"], item["order"])

            full, client = [total(filter(keep, rows[n])) for n in ("full", "keep")]
            n, m = [x["final_" + gate] for x in (full, client)]
            x, y = price(full, gate), price(client, gate)
            save = 1 - y / x if x and y else None
            if details or subset in ("all", "ER", "RE", *FORMS):
                print("slice", gate, subset, n, m, x, y, save)
            if subset not in FORMS and (not n or m < n or save is None or save < .05):
                passed = False
            if subset not in FORMS and save is not None:
                margins.append(save)
        print("recommend", gate, passed)
        if passed:
            print("miss_limit_5pct_joint", gate, 1 - .05 / min(margins))
    # Under a uniform independent pre-update miss probability, misses pay
    # precisely the full rate. This is a linear interpolation, not a workload.
    x, y = (total(rows[n])["tokens"] for n in ("full", "keep"))
    print("miss_zero_saving", 1 if y < x else 0)
    print("miss_limit_5pct", 1 - .05 * x / (x - y) if y < .95 * x else None)


def run():
    with contextlib.redirect_stdout(io.StringIO()):
        original = replay.replay()
        scores = measure.results()
    answers = {(a["seat"], a["task"]): a for a in original}
    assert len(answers) == 48
    programs = json.loads((HERE / "programs.json").read_text())
    for form, baseline in zip(FORMS, (15325, 16507, 16248), strict=True):
        assert sum(pricing.expenses(s)[0]["tokens"] for s, (_, _, f) in schedule().items()
                   if form == f) == baseline
    return {mode: [row for seat in schedule() for row in execute(mode, seat, answers, programs, scores)]
            for mode in MODES}


def table(rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, FIELDS, lineterminator="\n")
    writer.writeheader()
    for mode in MODES:
        writer.writerows(rows[mode])
    return stream.getvalue().encode()


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--new", type=Path, help="write a new table instead of checking the archive")
    p.add_argument("--details", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    rows = run()
    report(rows, args.details)
    data = table(rows)
    if args.new:
        with args.new.open("xb") as out:
            out.write(data)
    else:
        assert data == (HERE / "snapshot.csv").read_bytes()
    print("verified", sha256(data).hexdigest())
