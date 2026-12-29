"""Interleave whole operations on one in-memory document with two independent clients."""
from collections import Counter
from functools import lru_cache
from itertools import combinations
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retry_client import RetryClient as Client
from snapshot_client import Document, FULL, Version, rcs

BASE = b"".join(f"// line {i}\n".encode() for i in range(50))
KEY = "library"


def schedules():
    for first in combinations(range(12), 6):
        order = "".join("A" if i in first else "B" for i in range(12))
        for slot in range(13):
            yield order[:slot] + "=" + order[slot:]


def execute(order, client=Client, document=Document):
    # The reference model uses an integer revision and immutable source bytes.
    current, revision = BASE, 0
    clients = {key: client() for key in "AB"}
    step = Counter()
    retained = {}
    read, draft = {}, {}
    doc = document(BASE)
    counts = Counter()
    for key in order:
        if key == "=":
            doc.publish(current)
            revision += 1
        else:
            c = clients[key]
            attempt, action = divmod(step[key], 3)
            step[key] += 1
            if action == 0:
                reply = c.update(KEY, doc)
                if key in retained:
                    old = retained.pop(key)
                    assert reply.startswith(rcs.NOTE)
                    assert rcs._restore(old, reply[len(rcs.NOTE):], len(current)) == current
                    counts["reread_delta"] += 1
                else:
                    assert reply == FULL + current
                    counts["full"] += 1
                read[key] = revision, current
                assert not c.commit(KEY, doc)
                assert c.retained() == len(current)
            elif action == 1:
                suffix = f"// {key}.{attempt}\n".encode()
                draft[key] = read[key][1] + suffix
                assert c.stage(KEY, doc, lambda data: data + suffix) == draft[key]
                assert c.retained() == len(read[key][1]) + len(draft[key])
            else:
                version, issued = read.pop(key)
                candidate = draft.pop(key)
                wrote = c.commit(KEY, doc, keep_on_conflict=True)
                assert wrote == (version == revision), "wrong revision"
                if wrote:
                    current = candidate
                    revision += 1
                    counts["accepted"] += 1
                    assert c.retained() == 0
                else:
                    retained[key] = issued
                    counts["stale"] += 1
                    counts["same_bytes"] += issued == current
                    assert c.retained() == len(issued), "wrong retained size"
                assert not c.commit(KEY, doc)
                try:
                    c.stage(KEY, doc, lambda _: candidate)
                except ValueError:
                    pass
                else:
                    raise AssertionError("stage without update")
        assert doc.read().data == current
    assert step == {"A": 6, "B": 6}
    return counts


class ByteEquality(Document):
    """Negative control. A new publication with identical bytes would be lost."""
    def replace(self, expected, data):
        now = self.read()
        return super().replace(now if now.data == expected.data else expected, data)


class DraftBase(Client):
    """Negative control. Keep the unaccepted draft instead of the issued text."""
    def commit(self, key, doc, *, keep_on_conflict=False):
        data = self._pending
        ok = super().commit(key, doc, keep_on_conflict=keep_on_conflict)
        if not ok and data is not None and keep_on_conflict:
            self._version = Version(data)
        return ok


def audit():
    orders = list(schedules())
    assert len(orders) == len(set(orders)) == 12012
    outcomes = Counter()
    total = Counter()
    for order in orders:
        result = execute(order)
        assert result["accepted"] + result["stale"] == result["full"] + result["reread_delta"] == 4
        outcomes[result["accepted"]] += 1
        total.update(result)
    print("schedules", len(orders), "by accepted", dict(sorted(outcomes.items())))
    print("events", dict(sorted(total.items())))
    for client, doc, reason in ((Client, ByteEquality, "wrong revision"),
                                (DraftBase, Document, "wrong retained size")):
        try:
            execute("A=AAAAABBBBBB", client, doc)
        except AssertionError as error:
            assert str(error) == reason
            print("detected", reason)
        else:
            raise AssertionError("missed negative control")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    # Repeat only the deterministic, external diff -n computation from cache.
    with patch.object(rcs, "_diff", lru_cache(maxsize=256)(rcs._diff)):
        audit()
        print("diff invocations", rcs._diff.cache_info().misses)
