"""An independent lexical oracle. Python scopes are copies of name dictionaries."""

from collections import Counter

import headers_check as headers
from syntax01 import Node


class Outside(Exception):
    pass


class Reference:
    def __init__(self, source):
        p = headers.Observe(source, True).parse()
        self.items = p.original
        self.tree = p
        self.indices = {site: i for i, (_, site) in enumerate(self.items)}
        self.targets = [0] * len(self.items)
        self.roles = {}
        self.functions = {
            name: self.indices[entry[0]] + 2 for name, entry in p.functions.items()
        }
        self.calls = {}
        self.functions_by_id = {}
        for name, lo, hi, _, body, _ in p.heads:
            if not body:
                continue
            env = {}
            for param, _, _ in p.spans[lo:hi]:
                key = self.items[param][0]
                self.declare(env, param, key, "param")
            fn = self.items[name][0]
            self.block(env, p.functions[fn][3], fn)

    def put(self, site, target, role):
        assert site not in self.roles
        self.targets[site] = target
        self.roles[site] = role
        if target:
            assert self.items[site][0] == self.items[target - 1][0]

    def declare(self, env, i, name, role):
        assert self.items[i][0] == name
        if name in env:
            self.put(i, env[name], "shadow")
        else:
            env[name] = i + 1
            self.put(i, i + 1, role)

    def expression(self, env, x, fn):
        if isinstance(x, (list, tuple)):
            for child in x:
                self.expression(env, child, fn)
        if not isinstance(x, Node):
            return
        if x.op == "bind":
            raise Outside(x.pos)
        if x.op == "id":
            i = self.indices[x.pos]
            name = x.args[0]
            self.put(i, env.get(name, 0), "local" if name in env else "missing")
            self.functions_by_id[i] = fn
        elif x.op == "call" and x.args[0].op == "id":
            head, args = x.args
            i = self.indices[head.pos]
            name = head.args[0]
            self.put(
                i,
                self.functions.get(name, 0),
                "call" if name in self.functions else "absent",
            )
            self.calls[x.pos] = i
            self.functions_by_id[i] = fn
            self.expression(env, args, fn)
        else:
            self.expression(env, x.args, fn)

    def block(self, outer, statements, fn):
        env = outer.copy()
        for s in statements:
            if s.op in ("let", "var"):
                self.expression(env, s.args[2], fn)
                self.declare(env, self.indices[s.pos] + 1, s.args[0], "decl")
            elif s.op in ("if", "while", "loop"):
                self.expression(env, s.args[0], fn)
                self.block(env, s.args[1], fn)
                self.block(env, s.args[2], fn)
            else:
                self.expression(env, s.args, fn)

    def stats(self):
        return Counter(self.roles.values())
