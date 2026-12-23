"""Private semantic consumer of B4. This module has no parsing or scope walk."""


class Targets:
    def __init__(self, items, links):
        if len(links) != len(items):
            raise ValueError("binding table length")
        self.items = items
        self.links = links
        self.indices = {pos: i for i, (_, pos) in enumerate(items)}

    def identifier(self, pos):
        return self.links[self.indices[pos]]

    def declaration(self, pos):
        # The statement position is the let/var keyword.
        return self.indices[pos] + 2

    def shadow(self, pos):
        decl = self.declaration(pos)
        return self.links[decl - 1] != decl

    def function(self, pos):
        target = self.identifier(pos)
        if not target:
            raise ValueError("missing direct function")
        return self.items[target - 1][0]

    def arguments(self, pos, params):
        if not params:
            return {}
        result = {}
        # The first self-links following fn are the formal parameters.
        i = self.indices[pos] + 2
        for name, value in params.items():
            while self.links[i] != i + 1:
                i += 1
            if self.items[i][0] != name:
                raise ValueError("wrong parameter declaration")
            result[i + 1] = value
            i += 1
        return result
