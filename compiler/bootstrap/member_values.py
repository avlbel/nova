"""Private B4 field descriptors. A link is not permission to access a value."""

from bind_values import Targets


class Members(Targets):
    def __init__(self, items, links):
        super().__init__(items, links)
        self.members = {}

    def register(self, owner, table, fields, lo, hi):
        for i in range(lo, hi):
            at = fields[i][0]
            name = self.items[at][0]
            self.members[at + 1] = owner, name, table[name]

    def member(self, node, receiver, records):
        name = node.args[1]
        # Synthetic nodes may not have a token. Only direct fields of
        # conditional snapshots have nonzero targets in the B4 tables.
        site = getattr(node, "member_token", None)
        target = self.links[site] if site is not None else 0
        if not target:
            return records.get(receiver, {}).get(name)
        desc = self.members.get(target)
        if desc is None or desc[0] != receiver or desc[1] != name:
            raise RuntimeError("inconsistent snapshot field")
        return desc[2]
