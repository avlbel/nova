"""Audit protected bytes and the local Queue work independently of the numerical oracle."""
from collections import Counter
import re
from cards import ZONES, config, excerpt, schedule, source
from records import capture


def audit():
    _, _, sessions = capture()
    totals = Counter()
    for seat in schedule():
        s = sessions[seat]
        assert s.foreign == 2 and s.index == 2
        for t, phase, index, changed, verdict in s.attempts:
            if verdict != "ok":
                continue
            b = s.group if phase == "final" else -1
            base = source(t,b)
            lo, hi = ZONES[t][0][0], ZONES[t][-1][-1]
            prefix = excerpt(base, 1, lo-1)
            suffix = b"".join(base.splitlines(True)[hi:])
            assert changed.startswith(prefix) and changed.endswith(suffix)
            zone = changed[len(prefix):-len(suffix)]
            if t == "W":
                middle = excerpt(base, 208, 236)
                assert zone.count(middle) == 1
                assert f"daily: {config(t,b)[1]},".encode() in prefix
            else:
                assert f"hash * {config(t,b)[1]}".encode() in suffix
                # These particular edits contain no loops, calls or allocation.
                assert not re.search(rb"\b(while|loop|fn|Array|String|Store|Pool)\b|\w\s*\(", zone)
            if phase == "final":
                assert s.commits[t] == changed
            totals[t,phase] += 1
    return totals


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    for key, n in sorted(audit().items()):
        print(*key,n)
