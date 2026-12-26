"""Recompute the changed B4 results and compare source positions on continued refusals."""

from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import sys

import driver_check as dc
from native_check import HERE, check
from subset import Compiler, Error


def audit(before, after):
    log = (HERE / "diagnostic-results/discard-replay.txt").read_text().splitlines()
    cases, seen = defaultdict(dict), {}
    for entry in log:
        if entry.startswith("delta "):
            _, group, index, digest, python, reason = entry.split()
            assert int(index) not in cases[int(group)]
            cases[int(group)][int(index)] = digest, python, reason
    counts = Counter()
    shifted = Counter()
    for group, rows in sorted(cases.items()):
        for i, text in enumerate(dc.inputs(10000, None if not group else group - 1)):
            if i not in rows:
                continue
            digest, python, reason = rows.pop(i)
            raw = text.encode()
            assert digest == sha256(raw).hexdigest()
            old = dc.decode(raw, check(before, raw)[1])
            assert (old["code"], old["reason"]) == ("B4_CHECK", "type_mismatch")
            rc, err = check(after, raw)
            try:
                Compiler(text).build(library=True)
            except Error as ex:
                assert rc == 2 and ex.code == python
                d = dc.decode(raw, err)
                assert (d["code"], d["reason"]) == ("B4_CHECK", reason)
                shifted[d["pos"] == ex.pos, reason] += 1
                if ex.pos != d["pos"]:
                    print("location", group, i, reason, d["pos"], ex.pos)
            else:
                assert rc == 0 and python == reason == "ok"
            assert seen.setdefault(digest, reason) == reason
            counts[reason] += 1
            if not rows:
                break
        assert not rows
    assert counts.total() == 438
    print("changed", counts.total(), len(seen))
    for k in sorted(counts):
        print(k, counts[k], Counter(seen.values())[k])
    for key in sorted(shifted):
        print("position", *key, shifted[key])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    audit(*[Path(name).resolve() for name in sys.argv[1:]])
