"""Private single-session client and in-memory compare-and-exchange document."""
from dataclasses import dataclass
from threading import Lock

if __package__:
    from . import reader, rcs_packet as rcs, seen
else:
    import reader
    import rcs_packet as rcs
    import seen


FULL = b"FULL\n"


@dataclass(frozen=True, eq=False)
class Version:
    data: bytes


class Document:
    """Version identity is local and never reused, even if the bytes return to A."""

    def __init__(self, data):
        self._lock = Lock()
        self.publish(data)

    def publish(self, data):
        seen.validate(data)
        with self._lock:
            self._current = Version(data)

    def read(self):
        with self._lock:
            return self._current

    def replace(self, expected, data):
        seen.validate(data)
        with self._lock:
            if self._current is not expected:
                return False
            self._current = Version(data)
            return True


def render(base, target):
    """Compare visible reply sizes and verify a chosen delta before handing it out."""
    if (base is not None and len(base) + len(target) <= reader.MAX_BYTES
            and base.count(b"\n") + target.count(b"\n") <= reader.MAX_LINES):
        script = rcs._diff(base, target)
        if len(rcs.NOTE) + len(script) < len(FULL) + len(target):
            if rcs._restore(base, script, len(target)) != target:
                raise ValueError("unexpected snapshot reply")
            return rcs.NOTE + script
    return FULL + target


class Client:
    """One sequential conversation. Separate clients may race on a document."""

    def __init__(self):
        self.evict()

    def evict(self):
        self._key = self._doc = self._version = self._pending = None
        self._editable = False

    def _matches(self, key, doc):
        return self._doc is doc and self._key == key

    def _remember(self, key, doc, version, editable):
        self._key, self._doc, self._version = key, doc, version
        self._editable = editable

    def card(self, key, doc):
        self.evict()
        version = doc.read()
        self._remember(key, doc, version, False)
        return version.data

    def update(self, key, doc, *, delta=True):
        base = self._version.data if delta and self._matches(key, doc) else None
        self.evict()
        version = doc.read()
        reply = render(base, version.data)
        self._remember(key, doc, version, True)
        return reply

    def stage(self, key, doc, transform):
        self._pending = None
        if not self._matches(key, doc) or not self._editable:
            raise ValueError("no editable snapshot")
        version = self._version
        data = transform(version.data)
        seen.validate(data)
        if self._version is not version or not self._editable or not self._matches(key, doc):
            raise ValueError("snapshot changed during edit")
        self._pending = data
        return data

    def commit(self, key, doc, *, keep_on_conflict=False):
        """Optionally keep the last delivered base for a new read, never the draft."""
        if self._pending is None:
            return False
        if not self._matches(key, doc):
            self.evict()
            return False
        version, data = self._version, self._pending
        self.evict()
        if doc.replace(version, data):
            return True
        if keep_on_conflict:
            self._remember(key, doc, version, False)
        return False

    def retained(self):
        """Count logical source bytes, excluding metadata and the document store."""
        return (len(self._version.data) if self._version else 0) + len(self._pending or b"")
