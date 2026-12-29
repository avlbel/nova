"""Replay every visible attempt. Validate each compilable text on its own input."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import re

from experiment import (HERE, MODES, SHIFT, assigned, build, desk, invitation, judge,
                        seats, source)
from bench import CC, assess
from oracle import digest
from records import save_csv, table

CONFIGS = [(cc, san) for cc in CC for san in (False, True)]


def replay(folder):
    from reader import tokens
    replies = json.loads((folder/"responses.json").read_text())
    assert set(replies) == set(seats()) == {p.stem for p in folder.glob("*.jsonl")}
    attempts, actions, units = [], [], {}
    for key, (triad, mode) in seats().items():
        events = desk.read_log(folder, key)
        final, asked, answered = replies[key]
        assert min(asked, answered) >= 0
        with assigned(key):
            session = desk.replay(key, events)
            commands = [tokens(desk.command(key, e["args"])) for e in events]
        outputs = [tokens(e["text"]+"\n") for e in events]
        counts = Counter(e["args"][0] for e in events)
        elapsed = events[-1]["end"] - events[0]["start"] if events else 0
        complete = session.index == 2 and final == desk.DONE
        rejected = [n for n,e in enumerate(events) if e["text"].startswith(("Ошибка", "Исчерпан"))]
        fee = tokens(invitation(key))
        committed = digest(session.commits["F"]) if "F" in session.commits else ""
        actions.append(dict(seat=key, triad=triad, mode=mode, invite=fee, card=outputs[0] if outputs else 0,
                            input=fee+sum(outputs)+answered, output=sum(commands)+tokens(final)+asked,
                            extra=asked+answered, actions=len(events), edits=counts["edit"],
                            again=counts["again"], stale=session.foreign, errors=len(rejected),
                            error_tokens=sum(commands[n]+outputs[n] for n in rejected),
                            denied=sum(e["text"] == desk.DENIED for e in events),
                            interval_ns=elapsed, desk_ns=sum(e["end"]-e["start"] for e in events),
                            complete=int(complete), commit=committed))
        for task, phase, index, changed, verdict in session.attempts:
            assert task == "F"
            first = phase == "first"
            choices = {v:judge(changed, v) if changed else verdict for v in MODES}
            assert choices[mode] == verdict
            accepted = [v for v in MODES if choices[v] == "ok"]
            assert ("base" in accepted) == ("hint" in accepted)
            assert not accepted or "elseif" in accepted
            sha = digest(changed) if changed else ""
            emitted = ""
            if changed:
                original = source(task, -1 if first else 0)
                assert changed.startswith(b"".join(original.splitlines(True)[:9]))
            if accepted:
                code, = {build(changed,v) for v in accepted}
                emitted = digest(code.encode())
                item = (changed, code, 0 if first else SHIFT)
                assert units.setdefault(sha,item) == item
            chain = bool(changed and re.search(rb"\belse\s+if\b", changed))
            attempts.append(dict(seat=key, phase=phase, attempt=index, sha=sha,
                                 accepted=int(verdict=="ok"), chain=int(chain), code=emitted, **choices))
    return actions, attempts, units


def evaluate(units, out):
    with out.open("x") as f:
        for i, (sha, (raw, code, shift)) in enumerate(units.items()):
            for cc, san in CONFIGS:
                row = assess(code, shift, cc=cc, san=san)
                print(json.dumps([sha, shift, cc, san, row], sort_keys=True), file=f, flush=True)
            print(i+1, len(units), sha[:8], flush=True)


def controls(units, path):
    oracle = json.loads((HERE/"native/fingerprints.json").read_text())
    passed = {}
    with path.open() as f:
        for sha, (raw, code, shift) in units.items():
            results = set()
            for cc,san in CONFIGS:
                name,offset,compiler,guard,r = json.loads(next(f))
                assert (name,offset,compiler,guard) == (sha,shift,cc,san)
                assert r["sha"] == digest(code.encode())
                expected = oracle["hidden"+str(shift)]
                assert r["cases"] == expected["cases"] and r["expected"] == expected["expected"]
                assert isinstance(r["ok"],bool) and (r["ok"] == ("reason" not in r))
                results.add(r["ok"])
            assert len(results) == 1
            passed[sha] = results.pop()
        assert next(f,None) is None
    return passed


def review(units, folder):
    """Produce anonymous program files to review the remaining non-testable constraints."""
    folder.mkdir()
    for sha,(raw,code,shift) in units.items():
        (folder/f"{sha}.nova").write_bytes(raw)


def checked(folder, out, *, new=False):
    actions, attempts, units = replay(folder)
    for name, rows in (("actions",actions),("attempts",attempts)):
        path = out/(name+".csv")
        if new:
            save_csv(path, rows)
        else:
            assert table(path) == [{k:str(v) for k,v in row.items()} for row in rows]
    if new:
        evaluate(units,out/"checked.jsonl")
    passed = controls(units, out/"checked.jsonl")
    return actions, attempts, units, passed


def programs(folder, out, dest):
    actions, attempts, units, passed = checked(folder, out)
    exclusions = json.loads((out/"review.json").read_text())
    assert set(exclusions) <= set(units) and all(exclusions.values())
    dest.mkdir()
    for a in actions:
        sha = a["commit"]
        if a["complete"] and passed.get(sha) and sha not in exclusions:
            _,code,shift = units[sha]
            assert shift == SHIFT
            (dest/(a["seat"]+".c")).write_text(code)


if __name__ == "__main__":
    p = ArgumentParser()
    group = p.add_mutually_exclusive_group()
    group.add_argument("--new", type=Path)
    group.add_argument("--entries", type=Path)
    group.add_argument("--review", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    live = HERE/"live"
    folder = args.new or HERE/"checks"
    if args.review:
        review(replay(live)[2], args.review)
    elif args.entries:
        programs(live, folder, args.entries)
    else:
        if args.new:
            folder.mkdir()
        people, edits, units, accepted = checked(live, folder, new=bool(args.new))
        print(len(people), len(edits), len(units), sum(accepted.values()))
