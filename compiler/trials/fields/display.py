"""What if the agent saw each obligation only once? No grading from a display."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from impact.terms.registry import Version, dump
from trials.fields.case import ARMS, HERE, SEATS, KEYS, LIMIT, contract, digest
from trials.fields.play import QUIZ, answer, evidence, token_counter
from trials.fields.score import sessions, tables
from trials.pick.fold import expand
from versus_c.calls.measure import read, write

MODES = ("observed", "brief", "roster", "except", "floor")
QUESTION = QUIZ[QUIZ.index(" К каждой") :]
LINE = re.compile(
    r"([a-zA-Z_][a-zA-Z_0-9]*) ([0-9]+)\.\.([0-9]+) (выполнено|неизвестно|нарушено)(.*)"
)
CHANGE = re.compile(r" требуется ([0-9]+)=([0-9]+)→([0-9]+)(?: |$)")
OK = " выполнено прочих 0"
EXCEPT = " кроме следующих строк"


def requirements(text):
    """Recover conditions from our own expanded rendering, never an execution result."""
    header, *body = text.splitlines()
    target, count, _ = header.split()
    if int(count) != len(body):
        raise ValueError("count")
    rows = []
    for line in body:
        match = LINE.fullmatch(line)
        if not match:
            raise ValueError("row")
        name, lo, hi, _, tail = match.groups()
        row = dict(entry=name, lo=int(lo), hi=int(hi))
        if tail.startswith(" требуется"):
            change = CHANGE.match(tail)
            if not change:
                raise ValueError("transition")
            row["change"] = list(map(int, change.groups()))
        rows.append(row)
    return Version(dump(dict(target=target, checks=rows)))


def encode(original):
    header, *body = original.splitlines()
    choices = Counter(tail for row in body if (tail := row.partition(" ")[2]).endswith(OK))
    if not choices:
        return original
    common = choices.most_common(1)[0][0]
    exceptions = [line for line in body if line.partition(" ")[2] != common]
    return "\n".join([header, common + EXCEPT, *exceptions])


def restore(short, roster, original):
    """Require the actual trusted report. A missing exception must never turn into success."""
    header, second, *tail = short.splitlines()
    if second.endswith(EXCEPT):
        default = second.removesuffix(EXCEPT)
        if not re.fullmatch(r"[0-9]+\.\.[0-9]+" + OK, default):
            raise ValueError("default")
        overrides = {line.split()[0]: line for line in tail if line}
        if len(overrides) != len(tail) or not overrides.keys() <= set(roster):
            raise ValueError("duplicate or unknown exception")
        text = "\n".join([header, *[overrides.get(k, k + " " + default) for k in roster]])
    else:
        text = short
    if text != original or [r.split()[0] for r in text.splitlines()[1:]] != list(roster):
        raise ValueError("incomplete or stale display")
    return text


def version(m, report):
    expanded = expand(report.rstrip("\n"))
    v = Version(dump(contract(m)))
    assert requirements(expanded) == v
    roster = ["risk", *KEYS[m[0]]]
    short = encode(expanded)
    assert restore(short, roster, expanded) == expanded
    return short + "\n"


def simulated(log, seat, cost, mode, tokens):
    arm = SEATS[seat][2]
    if arm == "tests" or mode == "observed":
        return int(cost["total"])
    delta = 0
    credit = {}
    for i, e in enumerate(log):
        status, original, charges = answer(seat, log[:i], e["args"], tokens)
        assert e["sha256"] == digest(original + "\n") and e["tokens"] == tokens(original + "\n")
        text = original
        if status in ("start", "final") and charges:
            m, n = next(iter(charges.items()))
            msg, report = evidence(m, arm)
            assert text.count(msg + report) == 1 and n == tokens(report)
            compact = version(m, report)
            shown = {"brief": report, "roster": report, "except": compact, "floor": ""}[mode]
            credit[m] = n - tokens(shown)
            assert credit[m] >= 0
            text = text.replace(msg + report, shown).replace(QUIZ, QUESTION)
            if mode == "roster":
                names = " ".join(KEYS[m[0]])
                assert (
                    " ".join(line.split()[0] for line in expand(report.rstrip()).splitlines()[2:])
                    == names
                )
                text = text.replace("клиенты " + names, "клиенты в отчёте кроме risk")
            text = text.replace(f"осталось {LIMIT - n}", f"осталось {LIMIT - n + credit[m]}")
        elif status in ("read", "find"):
            body, _, balance = text.rpartition("осталось ")
            text = body + "осталось " + str(int(balance) + credit[e["module"]])
        else:
            assert status in ("first", "final")
        delta += tokens(text + "\n") - e["tokens"]
    return int(cost["total"]) + delta


def evaluate(save=False):
    tokens = token_counter()
    logs, _ = sessions()
    costs, _ = tables()
    rows = []
    examples = {}
    for cost in costs:
        s = cost["seat"]
        data = {m: simulated(logs[s], s, cost, m, tokens) for m in MODES}
        rows.append(dict(seat=s, arm=cost["arm"], **data))
    for m in sorted({e["module"] for log in logs.values() for e in log}):
        old = evidence(m, "full")[1]
        new = version(m, old)
        examples[m] = dict(original=old, short=new, before=tokens(old), after=tokens(new))
    path = HERE / "display.csv"
    file = HERE / "renderings.json"
    if save:
        write(path, rows)
        with file.open("x") as f:
            print(json.dumps(examples, ensure_ascii=False, indent=2), file=f)
    assert read(path) == [{k: str(v) for k, v in r.items()} for r in rows]
    assert json.loads(file.read_text()) == examples


def report():
    rows = read(HERE / "display.csv")
    costs, matches = tables()
    assert [r["observed"] for r in rows] == [r["total"] for r in costs]
    assert [r["seat"] for r in rows] == list(SEATS)
    assert all(r["arm"] == SEATS[r["seat"]][2] for r in rows)
    for m, r in json.loads((HERE / "renderings.json").read_text()).items():
        assert version(m, r["original"]) == r["short"]
        print(m, r["before"], r["after"])
    print(*MODES)
    for arm in ARMS:
        successes = sum(
            ok
            for (s, m, stage), (_, ok) in matches.items()
            if stage == "final" and SEATS[s][2] == arm
        )
        print(
            arm,
            *[
                round(sum(int(r[k]) for r in rows if r["arm"] == arm) / successes, 2)
                if successes
                else None
                for k in MODES
            ],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--save", action="store_true")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if args.save or args.verify:
        evaluate(args.save)
    report()
