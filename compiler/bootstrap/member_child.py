"""Run in the installed compiler. Only tests mutate the binding table."""

from collections import Counter
import json
import sys

from compiler01 import Compiler, Error
from tree_adapter import Parser


def fields(p):
    items = p.bindings.items
    return [i for i, (word, _) in enumerate(items)
            if word == "cost" and items[i-1][0] == "."]


def compile_one(text, edits=(), *, require_link=False):
    p = Parser(text).parse()
    links = p.bindings
    slots = fields(p)
    links.links = list(links.links)
    for slot, value in edits:
        links.links[slots[slot]] = value
    if require_link:
        class NoLookup(dict):
            def get(self, key, default=None):
                if key == "cost":
                    raise AssertionError("repeated field lookup")
                return super().get(key, default)

        for name in ("Job", "Task"):
            p.records[name] = NoLookup(p.records[name])
    try:
        comp = Compiler(text, _parsed=p)
        return ("ok", comp.build(True), comp.info)
    except Error as e:
        return (e.code, e.pos, e.message, e.related)
    except RuntimeError as err:
        if str(err) != "inconsistent snapshot field":
            raise
        return ("inconsistent",)


def check(inputs):
    text, *errors = inputs
    p = Parser(text).parse()
    links = p.bindings
    left, right = fields(p)
    job, task = (links.links[i] for i in (left, right))
    assert job and task and job != task, (job, task)
    assert links.items[job-1][0] == links.items[task-1][0] == "cost"
    key = next(i+1 for i, (word, _) in enumerate(links.items) if word == "key")
    expected = compile_one(text)
    assert expected[0] == "ok" and compile_one(text, require_link=True) == expected
    assert compile_one(text, [(0, 0), (1, 0)]) == expected
    for target in (task, key, len(links.items)+10):
        assert compile_one(text, [(0, target)]) == ("inconsistent",)
    assert compile_one(text, [(1, job)]) == ("inconsistent",)
    # Check that the descriptor's type is actually consumed. Change only a
    # trusted test fixture, never a production installation or its source.
    p.bindings.members[job] = ("Job", "cost", "bool")
    try:
        Compiler(text, _parsed=p).build(True)
    except Error as err:
        assert err.code == "E_TYPE", err
    else:
        raise AssertionError("field descriptor ignored")
    count = Counter()
    for source in errors:
        original = compile_one(source)
        assert original[0].startswith("E_")
        actual = compile_one(source, [(0, len(source) + 99)])
        assert actual == original, (original, actual)
        count[actual[0]] += 1
    print("controls", job, task, dict(sorted(count.items())))


if __name__ == "__main__":
    check(json.load(sys.stdin))
