"""Find final correct texts and classify individual stages without pricing them yet."""
import json

from cards import digest, schedule
from records import capture, table
from vectors import PARTS


def transcript(folder):
    files, attempts, sessions = capture()
    assert [{k: str(v) for k,v in row.items()} for row in attempts] == table(folder / "attempts.csv")
    correct = {}
    for line in (folder / "checks.jsonl").read_text().splitlines():
        task, b, sha, checks = json.loads(line)
        key = (task, b, sha)
        assert key not in correct and set(checks) == {"native", "asan_ubsan"}
        assert all(set(m) == set(PARTS[task]) for m in checks.values())
        correct[key] = all(all(v == "ok" for v in m.values()) for m in checks.values())
    assert correct.keys() == files.keys()
    accepted, details = {}, []
    for seat in schedule():
        s = sessions[seat]
        for task in s.order:
            def history(phase):
                return [int(a["verdict"] == "ok" and correct[task, a["block"], a["sha"]])
                        for a in attempts if a["seat"] == seat and a["task"] == task and a["phase"] == phase]
            first, final = history("first") or [0], history("final") or [0]
            text = s.commits.get(task)
            sha = digest(text) if text is not None else ""
            ok = int(bool(sha and correct[task, s.group, sha]))
            assert ok == final[-1]
            if ok:
                accepted[task, s.group, sha] = text
            details.append(dict(seat=seat, task=task, initial_try=first[0], initial=first[-1],
                                final_try=final[0], correct=ok, sha=sha))
    return accepted, details
