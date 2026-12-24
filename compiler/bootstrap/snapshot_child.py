"""Read the actual packed parser's events and targets from an installation."""

from hashlib import sha256
import json
import sys

from compiler01 import Compiler
from tree_adapter import Parser


def controls(source):
    parsed = Parser(source).parse()
    original = parsed.bindings
    slots = [i for i, (word, _) in enumerate(original.items) if word == "let"]
    ids = [original.links[i] for i in slots]
    assert len(set(ids)) == 2 and all(ids)
    assert [original.items[j - 1][0] for j in ids] == ["Job", "Task"]
    expected = Compiler(source).build(True)
    for value in (0, ids[1]):
        p = Parser(source).parse()
        table = p.bindings
        table.links = list(table.links)
        table.links[slots[0]] = value
        try:
            actual = Compiler(source, _parsed=p).build(True)
        except RuntimeError as err:
            assert value and str(err) == "inconsistent snapshot type"
        else:
            assert not value and actual == expected
    print("facts Job Task controls 2")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        controls(sys.stdin.read())
    else:
        for line in sys.stdin:
            p = Parser(json.loads(line)).parse()
            data = [p.events, list(p.bindings.links)]
            print(sha256(json.dumps(data).encode()).hexdigest())
