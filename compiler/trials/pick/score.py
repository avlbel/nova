"""Audit the recorded exchange, public responses, private grades and transitions."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.pick.case import (HERE, SEATS, METHODS, COMMANDS, COST_LIMIT, SECONDS, OUT_LIMIT,
                              branches, digest)
from trials.pick.oracle import controls, grade
from trials.pick.play import answer, submitted, token_counter
from trials.pick.seal import setup
from versus_c.calls.measure import read, write


def sessions():
    logs = json.loads((HERE/"sessions.json").read_text())
    sealed = json.loads((HERE/"sealed.json").read_text())
    assert list(logs) == list(SEATS) and sealed["seats"] == {s:list(row) for s,row in SEATS.items()}
    assert sealed["oracle"] == digest((HERE/"oracle.py").read_text())
    for s, log in logs.items():
        statuses = [e["status"] for e in log]
        assert len(log) <= COMMANDS and log[0]["args"] == ["start"]
        assert log[0]["sha256"] == sealed["packets"][s]
        assert all(e["start"] <= e["end"] for e in log)
        assert all(a["end"] <= b["start"] for a,b in zip(log,log[1:]))
        assert log[-1]["start"]-log[0]["end"] <= SECONDS*10**9
        assert sum(e["tokens"] for e in log) <= OUT_LIMIT
        assert sum(e["read"] for e in log) <= COST_LIMIT
        assert statuses.count("first") == 1 and statuses[-1] == "final"
    return logs, sealed


def exchanges(logs, sealed):
    tokens = token_counter()
    assert setup(HERE/"oracle.py") == {k:v for k,v in sealed.items() if k != "ns_per_500_sets"}
    for s, log in logs.items():
        block, order, arm = SEATS[s]
        seen = list(order) if arm == "always" else []
        extra = 0
        for i, e in enumerate(log):
            status, text, count = answer(s, log[:i], e["args"], tokens)
            assert (status, tokens(text+"\n"), digest(text+"\n"), count) == (
                e["status"], e["tokens"], e["sha256"], e["read"])
            if status == "report":
                seen.extend(e["args"][1:])
                extra += e["tokens"]
            if status == "first":
                first = e
                if arm == "always":
                    # The tests-only response for the same first submissions.
                    control, = [k for k,(_,o,a) in SEATS.items() if o == order and a == "tests"]
                    _, base, _ = answer(control, log[:i], e["args"], tokens)
                    extra += e["tokens"]-tokens(base+"\n")
        assert len(set(seen)) == len(seen)
        received = sealed["launch"][s] + sum(e["tokens"] for e in log)
        sent = sum(tokens(" ".join(e["args"])) for e in log)
        yield dict(seat=s, arm=arm, block=block, order=order, commands=len(log), received=received,
                   sent=sent, total=received+sent, reading=sum(e["read"] for e in log),
                   before=sum(e["read"] for e in log[:log.index(first)]),
                   reports=len(seen), report_tokens=extra,
                   spec=sum(sealed["costs"][m]["spec_tokens"] for m in seen),
                   first_ns=first["start"]-log[0]["end"],
                   feedback_ns=sum(e["end"]-e["start"] for e in log if e["status"] in ("first","report")),
                   total_ns=log[-1]["end"]-log[0]["end"])


def hidden(logs):
    for seat, log in logs.items():
        _, order, arm = SEATS[seat]
        for stage in ("first", "final"):
            for m,code in submitted(order, log, stage).items():
                kind, changed, inside, outside, unknown, stopped = grade(m,code)
                yield dict(seat=seat, arm=arm, stage=stage, module=m, sha256=digest(code),
                           status=kind, required=changed, other=inside, outside=outside,
                           unknown=unknown, stopped=stopped)


def tables():
    logs, sealed = sessions()
    costs = read(HERE/"costs.csv")
    checks = read(HERE/"checks.csv")
    assert [r["seat"] for r in costs] == list(SEATS)
    for r in costs:
        s = r["seat"]
        block, order, arm = SEATS[s]
        assert (r["order"], r["arm"], int(r["block"])) == (order, arm, block)
        assert int(r["commands"]) == len(logs[s])
        assert int(r["total"]) == int(r["sent"])+int(r["received"])
        assert int(r["received"]) == sealed["launch"][s]+sum(e["tokens"] for e in logs[s])
    matches = {}
    for r in checks:
        s, m, stage = r["seat"], r["module"], r["stage"]
        _, order, arm = SEATS[s]
        assert r["arm"] == arm and stage in ("first","final")
        code = submitted(order, logs[s], stage)[m]
        assert r["sha256"] == digest(code)
        if r["status"] == "ok":
            assert not any(int(r[k]) for k in ("required","other","outside","unknown","stopped"))
        assert (s,m,stage) not in matches
        matches[s,m,stage] = (code,r["status"] == "ok")
    assert len(matches) == len(SEATS)*6
    return costs, matches


def report():
    costs, matches = tables()
    print("arm sessions first final fixed broken edits reports commands in out total tokens/ok medians_s")
    for mode in METHODS:
        rows = [r for r in costs if r["arm"] == mode]
        pairs = [(matches[r["seat"],m,"first"],matches[r["seat"],m,"final"])
                 for r in rows for m in "ABC"]
        counts = Counter((a,b) for (_,a),(_,b) in pairs)
        edited = sum(a != b for (a,_),(b,_) in pairs)
        first = sum(a for (_,a),_ in pairs)
        final = sum(b for _,(_,b) in pairs)
        totals = [sum(int(r[k]) for r in rows)
                  for k in ("reports","commands","received","sent","total")]
        times = [round(median(int(r[k]) for r in rows)/1e9,3)
                 for k in ("first_ns","feedback_ns","total_ns")]
        print(mode,len(rows),first,final,counts[False,True],counts[True,False],edited,
              *totals,round(totals[-1]/final,2) if final else None,*times)
    _, sealed = sessions()
    print("contract generation median us", round(median(sealed["ns_per_500_sets"])/500000,2))


def verify(root=None):
    if root:
        root.mkdir()
    logs, sealed = sessions()
    controls()
    for name, stream in (("costs",exchanges(logs,sealed)),("checks",hidden(logs))):
        data = list(stream)
        if root:
            write(root/(name+".csv"), data)
        else:
            assert read(HERE/(name+".csv")) == [{k:str(v) for k,v in r.items()} for r in data]
        print(name, len(data), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--verify", action="store_true")
    action.add_argument("--run", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.run or args.verify:
        verify(args.run)
    if not args.run:
        report()
