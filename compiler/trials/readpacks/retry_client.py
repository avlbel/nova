"""Private retry policy layered on the frozen client of the earlier experiment."""

if __package__:
    from .snapshot_client import Client
else:
    from snapshot_client import Client


class RetryClient(Client):
    def commit(self, key, doc, *, keep_on_conflict=False):
        """Keep only the issued base after a failed compare-and-exchange."""
        if not keep_on_conflict or self._pending is None or not self._matches(key, doc):
            return super().commit(key, doc)
        issued = self._version
        if super().commit(key, doc):
            return True
        self._remember(key, doc, issued, False)
        return False
