"""Child for member_coverage.py. Forward every lookup without changing its value."""

from hashlib import sha256
import json
import sys

from compiler01 import Compiler, Error


def observe(self, node, receiver, records):
    result = original(self, node, receiver, records)
    token = getattr(node, "member_token", None)
    expr = node.args[0]
    base = expr.args[0] if expr.op == "index" and sys.argv[1] == "origins" else expr
    use = self.indices.get(base.pos) if base.op == "id" else None
    target = self.links[token] if token is not None else None
    events.append((token, receiver, node.args[1], result, expr.op, use, target))
    return result


if __name__ == "__main__":
    if sys.argv[1] in ("observe", "origins"):
        from member_values import Members

        original = Members.member
        Members.member = observe
    for line in sys.stdin:
        events = []
        try:
            comp = Compiler(json.loads(line))
            result = json.dumps([comp.build(True), comp.info], sort_keys=True).encode()
            reply = ["ok", sha256(result).hexdigest()]
        except Error as err:
            reply = [err.code, err.pos, err.message, err.related]
        print(json.dumps([reply, events]))
