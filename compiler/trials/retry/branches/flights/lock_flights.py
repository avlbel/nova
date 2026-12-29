"""Freeze the invite, update, ground truth, replay code and assignments before recruitment."""
from collections import Counter
import json

from experiment import (HERE, MODES, NOTE, TASK, assigned, desk,
                        invitation, seats, source)
from oracle import digest


def exercise(key):
    mode = seats()[key][1]
    noop = "<<<\n        let h = report_hour(flight.hour)\n===\n        let h = report_hour(flight.hour) + 0\n>>>\n"
    illegal = "<<<\n    return hour\n===\n    return 17\n>>>\n"
    test = b"fn choose(b: bool) -> usize {\nif b { return 1 } else if b { return 2 }\nreturn 3\n}\n"
    with assigned(key):
        s = desk.Session(key)
        card = s.send(["card"])
        assert s.send(["edit",illegal],desk.check).startswith("Ошибка 1/3. формат")
        assert s.send(["edit",noop],desk.check) == desk.STALE
        assert s.send(["edit",noop],desk.check) == desk.DENIED
        update = s.send(["update"])
        assert update.startswith("--- base\n+++ next\n@@ -7 +7 @@")
        assert s.send(["edit",noop],desk.check) == "Записано. END"
        assert s.send(["again"]) == desk.DENIED
        assert s.commits["F"].startswith(b"".join(source("F",0).splitlines(True)[:9]))
        reply = desk.check(test)
        assert (reply == "ok") == (mode == "elseif")
        assert ("\nelse { if" in reply) == (mode == "hint")
        return card,update


def snapshot():
    from reader import tokens
    files = ("experiment.py","original.nova","start.py","oracle.py","bench.py","measure.py",
             "audit.py","AGENTS_PLAN.md","native/fingerprints.json","../variant.py",
             "../hint/hint.py","../round.py","../../desk.py","../../cards.py")
    groups = seats()
    assert len(groups) == 54 and Counter(groups.values()) == Counter(
        (i,mode) for i in range(18) for mode in MODES)
    (card,update), = set(exercise(key) for key in groups)
    return dict(assignments=groups, files={f:digest((HERE/f).read_bytes()) for f in files},
                invites={k:digest(invitation(k).encode()) for k in groups},
                sizes={k:tokens(v) for k,v in dict(task=TASK,terminal=NOTE,
                      source=source("F",-1).decode(),card=card+"\n",update=update+"\n").items()},
                invite_tokens=sorted(set(tokens(invitation(k)) for k in groups)),
                inputs=[digest(source("F",v)) for v in (-1,0)])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    print(json.dumps(snapshot(), ensure_ascii=False, sort_keys=True, indent=1))
