"""Reconstruct the owner deltas independently, including unresolved profile refusals."""

from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import sys

import driver_check as dc
from native_check import HERE, check
from subset import Compiler, Error


def audit(before, after):
    log = (HERE / "diagnostic-results/owner-replay.txt").read_text().splitlines()
    cases, seen = defaultdict(dict), {}
    for entry in log:
        if entry.startswith("delta "):
            _, group, index, digest, python, reason = entry.split()
            assert int(index) not in cases[int(group)]
            cases[int(group)][int(index)] = digest, python, reason
    counts, moved, positions = Counter(), Counter(), Counter()
    for group, rows in sorted(cases.items()):
        for i, text in enumerate(dc.inputs(10000, None if not group else group - 1)):
            if i not in rows:
                continue
            digest, python, reason = rows.pop(i)
            raw = text.encode()
            assert digest == sha256(raw).hexdigest()
            old = dc.decode(raw, check(before, raw)[1])
            assert (old["code"], old["reason"]) == ("B4_PROFILE", "body")
            rc, err = check(after, raw)
            try:
                Compiler(text).build(library=True)
            except Error as ex:
                assert rc == 2 and ex.code == python
                pos = ex.pos
            else:
                assert python == "ok"
                pos = None
            if rc:
                d = dc.decode(raw, err)
                assert old != d and d["reason"] == reason
                assert d["code"] == ("B4_PROFILE" if reason == "body" else "B4_CHECK")
                moved[reason, old["pos"] != d["pos"]] += 1
                if pos is not None:
                    positions[reason, pos == d["pos"]] += 1
            else:
                assert not err and python == reason == "ok"
            key = python, reason
            assert seen.setdefault(digest, key) == key
            counts[key] += 1
            if not rows:
                break
        assert not rows
    assert counts.total() == 534
    print("changed", counts.total(), len(seen))
    distinct = Counter(seen.values())
    for key in sorted(counts):
        print(*key, counts[key], distinct[key])
    for key in sorted(moved):
        print("position changed", *key, moved[key])
    for key in sorted(positions):
        print("matches Python", *key, positions[key])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    audit(*[Path(name).resolve() for name in sys.argv[1:]])
