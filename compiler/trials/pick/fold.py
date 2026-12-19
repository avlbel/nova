"""An offline display experiment. Preserve and reconstruct every original brief line."""
import argparse
from functools import lru_cache
from itertools import groupby
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from impact.batch.brief_cost import cases
from impact.batch.review import brief, inspect
from trials.pick.case import HERE, SEATS, branches, contract, digest, module
from trials.pick.play import answer, submitted, token_counter
from trials.pick.score import sessions, tables
from versus_c.calls.measure import read, write

NAME = r"[A-Za-z_][A-Za-z_0-9]*"
LIMITS = r"[0-9]+\.\.[0-9]+"
SUCCESS = re.compile(f"({NAME}) ({LIMITS}) выполнено прочих 0")
GROUP = re.compile(f"({LIMITS}) выполнено прочих 0 для ((?:{NAME} )+{NAME})")


def fold(text):
    """Only combine adjacent confirmed non-change rows from the trusted brief renderer."""
    head, *lines = text.split("\n")
    output = [head]

    def key(line):
        match = SUCCESS.fullmatch(line)
        return match[2] if match else None

    for bounds, group in groupby(lines, key):
        batch = list(group)
        if bounds and len(batch) > 1:
            names = " ".join(line.split()[0] for line in batch)
            output.append(f"{bounds} выполнено прочих 0 для {names}")
        else:
            output.extend(batch)
    return "\n".join(output)


def expand(text):
    head, *lines = text.split("\n")
    expanded = []
    for line in lines:
        if line[:1].isdigit():
            group = GROUP.fullmatch(line)
            if not group:
                raise ValueError("invalid group")
            expanded.extend(f"{k} {group[1]} выполнено прочих 0" for k in group[2].split())
        else:
            expanded.append(line)
    count = int(head.split()[1])
    if len(expanded) != count or len({s.partition(" ")[0] for s in expanded}) != count:
        raise ValueError("incomplete or duplicated entries")
    return "\n".join([head]+expanded)


@lru_cache(maxsize=None)
def response(m, code):
    raw = [module(m,v).encode() for v in (branches(m),code)]
    _, result = inspect(raw,contract(m),run=True,chains=True,reuse=True)
    return brief(result)


def compare():
    tokens = token_counter()
    for name,pair,spec,chains,expected in cases():
        code, result = inspect(pair,spec,run=True,chains=chains,reuse=True)
        assert code == expected
        text = brief(result)
        shorter = fold(text)
        assert expand(shorter) == text
        yield dict(case=name, count=1, old=tokens(text+"\n"), new=tokens(shorter+"\n"),
                   sha256=digest(shorter+"\n"))

    logs,_ = sessions()
    for s,log in logs.items():
        _, order, arm = SEATS[s]
        if arm == "tests":
            continue
        first = submitted(order,log,"first")
        idx, = [i for i,e in enumerate(log) if e["status"] == ("first" if arm == "always" else "report")]
        event = log[idx]
        _,text,_ = answer(s,log[:idx],event["args"],tokens)
        assert digest(text+"\n") == event["sha256"]
        control = 0
        if arm == "always":
            ref, = [k for k,(_,o,a) in SEATS.items() if o == order and a == "tests"]
            _,base,_ = answer(ref,log[:idx],event["args"],tokens)
            control = tokens(base+"\n")
        short = text
        modules = order if arm == "always" else event["args"][1:]
        for m in modules:
            full = response(m,first[m])
            reduced = fold(full)
            assert expand(reduced) == full
            assert short.count(m+" "+full) == 1
            short = short.replace(m+" "+full,m+" "+reduced)
        yield dict(case=s, count=len(modules), old=event["tokens"]-control,
                   new=tokens(short+"\n")-control, sha256=digest(short+"\n"))


def report(rows):
    costs,_ = tables()
    seats = {r["case"]:r for r in rows if r["case"] in SEATS}
    assert set(seats) == {s for s,(_,_,arm) in SEATS.items() if arm != "tests"}
    assert len(rows)==len(seats)+7
    assert all(0 < int(r["new"]) <= int(r["old"]) for r in rows)
    for r in costs:
        if r["seat"] in seats:
            entry = seats[r["seat"]]
            assert int(entry["count"]) == 3 and int(entry["old"]) == int(r["report_tokens"])
            print(r["seat"], entry["old"], entry["new"], round(100*(1-int(entry["new"])/int(entry["old"])),2))
    for arm in ("always","ask"):
        group = [r for r in costs if r["arm"]==arm]
        old = sum(int(r["total"]) for r in group)
        new = old + sum(int(seats[r["seat"]]["new"])-int(r["report_tokens"]) for r in group)
        print(arm,old,new,round(new/18,2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    a = p.add_mutually_exclusive_group()
    a.add_argument("--verify",action="store_true")
    a.add_argument("--run",type=Path)
    p.add_argument("--sample",action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.sample:
        print(fold(response("C",branches("C",True))))
    else:
        path = HERE/"fold.csv"
        if args.run or args.verify:
            rows = list(compare())
            if args.run:
                args.run.mkdir()
                path = args.run/"fold.csv"
                write(path,rows)
            else:
                assert read(path) == [{k:str(v) for k,v in r.items()} for r in rows]
        report(read(path))
