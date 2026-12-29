"""Replay visible messages and compile the same submissions in both grammars."""
from collections import Counter
import json
from pathlib import Path
import re

from round import HERE, MODES, assigned, build, desk, invitation, judge, seats
from cards import digest, excerpt, config, source
from records import table
from vectors import PARTS


def transcript(folder=HERE/"live"):
    from reader import tokens
    replies = json.loads((folder/"responses.json").read_text())
    assert set(replies) == set(seats()) == {p.stem for p in folder.glob("*.jsonl")}
    texts, attempts, costs, solutions = {}, [], [], {}
    for key, (b, i, mode) in seats().items():
        events = desk.read_log(folder, key)
        final, asked, answered = replies[key]
        with assigned(key):
            session = desk.replay(key, events)
            commands = [tokens(desk.command(key, e["args"])) for e in events]
        outputs = [tokens(e["text"]+"\n") for e in events]
        actions = Counter(e["args"][0] for e in events)
        elapsed = events[-1]["end"] - events[0]["start"] if events else 0
        complete = session.index == 2 and final == desk.DONE
        rejected = [n for n,e in enumerate(events) if e["text"].startswith(("Ошибка", "Исчерпан"))]
        costs.append(dict(seat=key, block=b, repeat=i, mode=mode, invite=tokens(invitation(key)),
                          input=tokens(invitation(key))+sum(outputs)+answered, actions=len(events),
                          output=sum(commands)+tokens(final)+asked, extra=asked+answered,
                          edits=actions["edit"], again=actions["again"], stale=session.foreign,
                          errors=len(rejected), error_tokens=sum(commands[n]+outputs[n] for n in rejected),
                          denied=sum(e["text"] == desk.DENIED for e in events), interval_ns=elapsed,
                          desk_ns=sum(e["end"]-e["start"] for e in events), complete=int(complete)))
        solutions[key] = digest(session.commits["Q"]) if "Q" in session.commits else ""
        for task, phase, index, changed, verdict in session.attempts:
            assert task == "Q"
            block = b if phase == "final" else -1
            pair = {v: judge(changed,v) if changed else verdict for v in MODES}
            assert pair[mode] == verdict and not (pair["base"] == "ok" != pair["elseif"])
            codes, constant = [], False
            if changed:
                for v in MODES:
                    if pair[v] == "ok":
                        codes.append(digest(build(changed.decode(), v).encode()))
                if codes:
                    assert len(set(codes)) == 1
                    original = source("Q", block)
                    prefix = excerpt(original,1,52)
                    suffix = b"".join(original.splitlines(True)[68:])
                    assert changed.startswith(prefix) and changed.endswith(suffix)
                    assert f"hash * {config('Q',block)[1]}".encode() in suffix
                    zone = changed[len(prefix):-len(suffix)]
                    # Conservative review flag. Inspect any call or loop manually.
                    constant = not re.search(rb"\b(while|loop|fn|Array|String|Store|Pool)\b|\w\s*\(", zone)
                    k = ("Q",block,digest(changed))
                    assert texts.setdefault(k,changed) == changed
                    if phase == "final" and verdict == "ok":
                        assert solutions[key] == k[-1] and session.foreign == 1
            attempts.append(dict(seat=key, block=block, mode=mode, phase=phase, attempt=index,
                                 verdict=verdict, **pair, sha=digest(changed) if changed else "",
                                 c=codes[0] if codes else "", simple=int(constant)))
    return texts, attempts, costs, solutions


def accepted(folder, live=HERE/"live"):
    texts, attempts, costs, solutions = transcript(live)
    for name, rows in (("actions",costs),("attempts",attempts)):
        assert [{k:str(v) for k,v in row.items()} for row in rows] == table(folder/(name+".csv"))
    correct = {}
    for line in (folder/"checks.jsonl").read_text().splitlines():
        task,b,sha,checks = json.loads(line)
        key = task,b,sha
        assert key not in correct and set(checks) == {"native","asan_ubsan"}
        assert all(set(m) == set(PARTS[task]) for m in checks.values())
        correct[key] = int(all(set(m.values()) == {"ok"} for m in checks.values()))
    assert correct.keys() == texts.keys()

    result, people = {}, []
    for row in costs:
        key = row["seat"]
        block = row["block"]
        sha = solutions[key]
        final = "Q",block,sha
        history = [a for a in attempts if a["seat"] == key]

        def passes(a, v):
            if a[v] != "ok":
                return 0
            return correct["Q",a["block"],a["sha"]]

        def series(phase, v="verdict"):
            return [passes(a,v) for a in history if a["phase"] == phase] or [0]

        first, last = series("first"), series("final")
        assert last[-1] == int(bool(sha and correct[final]))
        if last[-1]:
            result[final] = texts[final]
        people.append(dict(**row, tokens=row["input"]+row["output"], first=first[0], pre=first[-1],
                           updated=last[0], correct=last[-1], sha=sha,
                           fixed_base=series("first","base")[0], fixed_elseif=series("first","elseif")[0]))
    return result, people
