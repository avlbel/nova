"""Single trusted workspace. The caller supplies the current obligations independently."""

from base64 import urlsafe_b64encode
from dataclasses import dataclass
from hashlib import sha256
import json
import os

from impact.batch.review import Failure, inspect, load, parse


def dump(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def decode(text):
    if not isinstance(text, str):
        raise Failure("expected text")
    try:
        return load(text)
    except (ValueError, RecursionError) as exc:
        raise Failure("invalid JSON") from exc


@dataclass(frozen=True, init=False)
class Version:
    body: str
    key: str

    def __init__(self, text):
        data = decode(text)
        parse(data)
        body = dump(data)
        object.__setattr__(self, "body", body)
        digest = sha256(body.encode()).digest()
        object.__setattr__(self, "key", urlsafe_b64encode(digest).decode().rstrip("="))


def packet(current, previous=None):
    """Reuse the previous version, change one check, or send a full replacement."""
    if previous:
        msg = {"use": previous.key}
        if current == previous:
            return dump(msg)
        new, old = map(lambda v: load(v.body), (current, previous))
        a, b = new["checks"], old["checks"]
        if new["target"] == old["target"] and len(a) == len(b):
            rows = [i for i in range(len(a)) if a[i] != b[i]]
            if len(rows) == 1:
                return dump(dict(msg, row=rows[0], update=a[rows[0]]))
    return '{"full":' + current.body + "}"


def resolve(current, message, previous):
    """Accept only the current complete specification, including its order."""
    msg = decode(message)
    if not isinstance(msg, dict):
        raise Failure("invalid envelope")
    if set(msg) == {"full"}:
        proposed = Version(dump(msg["full"]))
    elif previous and msg.get("use") == previous.key:
        if set(msg) == {"use"}:
            proposed = previous
        elif set(msg) == {"use", "row", "update"}:
            spec = load(previous.body)
            i = msg["row"]
            if type(i) is not int or not 0 <= i < len(spec["checks"]):
                raise Failure("invalid position")
            spec["checks"][i] = msg["update"]
            proposed = Version(dump(spec))
        else:
            raise Failure("invalid update")
    else:
        raise Failure("missing or stale base")
    if proposed != current:
        raise Failure("obsolete obligations")
    return proposed


class Session:
    """One recent exact answer. Nothing is imported from a previous process."""

    def __init__(self, *, memo=True):
        self.previous = None
        self.memo = memo
        self._last = None
        self.hits = 0

    def check(self, raw, current, message, *, run=True, cost=None):
        try:
            if (
                run is not True
                or type(raw) is not tuple
                or len(raw) != 2
                or not all(type(s) is bytes for s in raw)
            ):
                raise Failure("need two trusted byte strings and permission to run")
            accepted = resolve(current, message, self.previous)
        except Failure as exc:
            return 2, dict(status="unknown", reason=str(exc))
        self.previous = accepted
        # Compiler, backend and fixed review options are constant within a session.
        key = raw, accepted, os.getenv("LANE_SANITIZE")
        if self.memo and self._last and self._last[0] == key:
            self.hits += 1
            return 0, load(self._last[1])
        self._last = None
        result = inspect(raw, load(accepted.body), run=True, chains=True, reuse=True, cost=cost)
        if self.memo and result[0] == 0:
            self._last = key, dump(result[1])
        return result
