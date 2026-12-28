"""Charge visible terminal traffic, including failures, without importing a tokenizer.

The check counters include batches. The check_tokens and check_all_tokens buckets
are disjoint. Automatic checking of a submission belongs to first_tokens.
"""
from collections import Counter
from fractions import Fraction
import json
from statistics import median

import contract
from cases import ROOT, TASKS, NAMES, read_log
import terminal


BUCKETS = ("card", "read", "check", "check_all", "first", "final", "denied")
EVENTS = ("signal", "diagnostic", "repair")
LIMITS = (1.10, 1.25, 2.00)


def exchanges(task, log, count):
    end = 0
    for row in log:
        assert row["task"] == task and row["args"]
        assert end <= row["start_ns"] <= row["end_ns"]
        end = row["end_ns"]
        yield count(" ".join(row["args"])), count(row["text"]), end - row["start_ns"]


def preparation(task, count):
    log = read_log(ROOT / "contracts" / (task + ".jsonl"))
    assert 2 <= len(log) <= 3 and log[-1]["text"] == terminal.DONE
    for i, row in enumerate(log):
        assert row["text"] == contract.response(task, log[:i], row["args"])
        assert i == len(log)-1 or row["text"] != terminal.DONE
    sent, received, service = map(sum, zip(*exchanges(task, log, count)))
    return dict(sent=sent, received=received, total=sent+received, commands=len(log),
                elapsed_ns=log[-1]["end_ns"] - log[0]["end_ns"], service_ns=service)


def diagnostics(text, batch):
    """The series process can exit successfully with rejected modules."""
    status, *lines = text.splitlines()
    if batch:
        assert status == "статус 0" and len(lines) == len(NAMES)
    elif status == "статус 0":
        assert not lines
    else:
        assert status == "статус 2" and len(lines) == 1 and lines[0] != "0"
    errors = [json.loads(line) for line in lines if line != "0"]
    assert all(e["code"] for e in errors)
    return len(errors)


def charge(setup, task, log, count, grade=None):
    """Count only accepted file accesses but charge all attempts. Prefixes include the reply."""
    prep = preparation(task, count)["total"]
    out = dict(sent=0, received=0, total=0, commands=len(log), preparation=prep,
               service_ns=0, elapsed_ns="", series_card_extra=0, denied=0,
               read_commands=0, read_files=0, check_commands=0, check_files=0,
               check_all=0, diagnostics=0, submissions=0, form_errors=0,
               resubmitted="", changed_patch="")
    out.update({k+"_tokens": 0 for k in BUCKETS})
    for name in EVENTS:
        out.update({name+"_"+k: "" for k in ("tokens", "charged", "commands", "ns")})
    seen = {"read": set(), "check": set()}
    first_patch = None

    def mark(name, index):
        if out[name+"_tokens"] == "":
            out[name+"_tokens"] = out["total"]
            out[name+"_charged"] = out["total"] + prep
            out[name+"_commands"] = index + 1
            out[name+"_ns"] = log[index]["end_ns"] - log[0]["end_ns"]

    for i, (sent, received, service) in enumerate(exchanges(task, log, count)):
        row = log[i]
        args, text = row["args"], row["text"]
        op = terminal.phase(log[:i], args, setup)
        assert (op == "deny") == (text == terminal.DENIED)
        out["sent"] += sent
        out["received"] += received
        out["total"] += sent + received
        out["service_ns"] += service
        bucket = op
        if op == "deny":
            bucket = "denied"
            out["denied"] += 1
        elif op == "card":
            assert text == terminal.card(task, setup)
            if setup["series"]:
                out["series_card_extra"] = received - count(terminal.card(task, dict(setup, series=False)))
        elif op in ("check", "read"):
            batch = args[1:] == ["all"]
            if batch:
                bucket = "check_all"
                out["check_all"] += 1
            names = NAMES if batch else args[1:]
            out[op+"_commands"] += 1
            out[op+"_files"] += len(names)
            seen[op].update(names)
            if op == "check":
                errors = diagnostics(text, batch)
                out["diagnostics"] += errors
                if errors:
                    mark("signal", i)
                    mark("diagnostic", i)
        else:
            assert op in ("first", "final")
            out["submissions"] += 1
            if op == "first":
                first_patch = args[1]
                if text.startswith("ошибка формы "):
                    out["form_errors"] += 1
                else:
                    assert text.startswith("отказов B4 ")
                    if int(text.split()[-1]) > 0:
                        mark("signal", i)
            else:
                assert i == len(log)-1 and text == terminal.DONE
                out["elapsed_ns"] = row["end_ns"] - log[0]["end_ns"]
                out["resubmitted"] = int(args[1] != "same")
                out["changed_patch"] = int(args[1] not in ("same", first_patch))
                if out["resubmitted"]:
                    try:
                        terminal.patch(task, setup["keys"][task], args[1])
                    except ValueError:
                        out["form_errors"] += 1
            if grade and grade["repaired_"+op] > 0:
                mark("repair", i)
        out[bucket+"_tokens"] += sent + received
    out.update(read_unique=len(seen["read"]), check_unique=len(seen["check"]),
               charged=out["total"] + prep)
    assert out["total"] == sum(out[k+"_tokens"] for k in BUCKETS)
    return out


def accepted(row, results, mode, limit):
    if not row["final"]:
        return False
    if mode == "correct":
        return True
    ratio, peak = results[mode, row["task"], row["program"]]
    return ratio <= limit and peak <= 32*1024


def arm(rows, series, results=None, mode="correct", limit=None):
    """Divide the cost of *all* presentations by the number meeting this criterion."""
    issued = Counter(r["task"] for r in rows)
    group = [r for r in rows if r["series"] == series]
    wins = sum(accepted(r, results, mode, limit) for r in group)
    values = {k:sum(r[k] for r in group) for k in ("first", "final", "charged", "total")}
    values.update(n=len(group), wins=wins, price=None, raw=None, shared=None)
    if wins:
        shared = sum(Fraction(r["preparation"], issued[r["task"]]) for r in group)
        values.update(price=Fraction(values["charged"], wins), raw=Fraction(values["total"], wins),
                      shared=(values["total"]+shared)/wins)
    return values


def comparison(a, b):
    """Keep 5% inclusive and test the counts before rounding."""
    if not a["wins"] or not b["wins"]:
        return None, "n/a"
    saving = 1 - b["price"]/a["price"]
    enough = saving >= Fraction(1, 20) and all(b[k] >= a[k] for k in ("first", "final", "wins"))
    return saving, "yes" if enough else "no"


def fmt(x, factor=1):
    return "n/a" if x is None else f"{float(x*factor):.2f}"


def describe(rows):
    fields = ("first", "final", "sent", "received", "total", "charged", "commands",
              "denied", "submissions", "resubmitted", "changed_patch", "form_errors",
              "read_commands", "read_files", "read_unique", "check_commands", "check_files",
              "check_unique", "check_all", "diagnostics", "series_card_extra")
    optional = ("interrupted", "repaired_first", "repaired_final", "new_errors_first", "new_errors_final")
    fields += tuple(k for k in optional if k in rows[0])
    print("task series n", *fields, "used_all", *(k+"_tokens" for k in BUCKETS))
    for label in (*TASKS, TASKS):
        for flag in (0,1):
            block = [r for r in rows if r["task"] in label and r["series"] == flag]
            print(label, flag, len(block), *(sum(r[k] for r in block if r[k] != "") for k in fields),
                  sum(r["check_all"] > 0 for r in block),
                  *(sum(r[k+"_tokens"] for r in block) for k in BUCKETS))
    print("task series field observed median")
    for flag in (0,1):
        block = [r for r in rows if r["series"] == flag]
        for field in ("commands", "elapsed_ns", "service_ns", *(k+"_charged" for k in EVENTS)):
            values = [r[field] for r in block if r[field] != ""]
            print(TASKS, flag, field, len(values), fmt(median(values) if values else None))


def report(rows, results=None):
    """Leave out both seats and both tasks together, recomputing shared preparation."""
    assert rows
    describe(rows)
    modes = [("correct", None)]
    if results is not None:
        modes += [(mode, limit) for mode in ("b4", "nova") for limit in LIMITS]
    cuts = [(label, "-", [r for r in rows if r["task"] in label]) for label in (*TASKS, TASKS)]
    cuts += [(TASKS, p, [r for r in rows if r["pair"] != p]) for p in sorted({r["pair"] for r in rows})]
    extra = ["reaches_5pct_with_counts"] if results is not None else []
    print("mode limit task omit_pair first0 first1 final0 final1 wins0 wins1",
          "price0 price1 raw0 raw1 shared0 shared1 saving_pct", *extra)
    for mode, limit in modes:
        for label, drop, group in cuts:
            sides = [arm(group, flag, results, mode, limit) for flag in (0,1)]
            saving, verdict = comparison(*sides)
            print(mode, fmt(limit), label, drop,
                  *(a[k] for k in ("first","final","wins") for a in sides),
                  *(fmt(a[k]) for k in ("price","raw","shared") for a in sides),
                  fmt(saving, 100), *([verdict] if extra else []))
