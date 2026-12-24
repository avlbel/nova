"""Private child of node_study.py, copied next to the compiler under test."""

from hashlib import sha256
import gc
import json
from pathlib import Path
import sys
import tracemalloc
import weakref

import compiler01
import syntax01
from hot import run
from syntax01 import Error, Node


def contract(slotted):
    assert Path(syntax01.__file__).resolve().parent == Path.cwd()
    assert compiler01.Node is Node
    lhs = Node("1:1", "id", ("a",))
    rhs = Node("1:3", "id", ("b",))
    expr = Node("1:2", "+", (lhs, rhs))
    assert repr(lhs) == "Node(pos='1:1', op='id', args=('a',))"
    assert list(expr.names()) == ["a", "b"]
    lhs.args = ("c",)
    assert lhs == Node("1:1", "id", ("c",)) and list(expr.names()) == ["c", "b"]
    assert hasattr(lhs, "__dict__") != slotted
    try:
        ref = weakref.ref(lhs)
    except TypeError:
        assert slotted
    else:
        assert not slotted and ref() is lhs
    try:
        lhs.additional = 1
    except AttributeError:
        assert slotted
    else:
        assert not slotted


def signature(value):
    return sha256(repr(value).encode()).hexdigest()


def corpus(texts):
    for text in texts:
        parsed = run(text)
        if isinstance(parsed[1], set):
            parsed = parsed[0], sorted(parsed[1]), parsed[2]
        try:
            comp = compiler01.Compiler(text)
            code = comp.build(library=True)
        except Error as err:
            value = err.code, err.pos, err.message, tuple(err.related)
        else:
            value = "ok", signature(code), signature(comp.info)
        print(signature(parsed), value[0], signature(value))


def reachable(value):
    todo = [value]
    seen = set()
    while todo:
        item = todo.pop()
        if isinstance(item, Node):
            if id(item) not in seen:
                seen.add(id(item))
                todo.append(item.args)
        elif isinstance(item, dict):
            todo.extend(item.values())
        elif isinstance(item, (list, tuple)):
            todo.extend(item)
    return len(seen)


def allocation(text):
    run(text)
    gc.collect()
    tracemalloc.start(1)
    result = run(text)
    gc.collect()
    live, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert isinstance(result[1], set)
    nodes = reachable(result)
    assert nodes > 0
    print(nodes, live, peak)


if __name__ == "__main__":
    assert __debug__ and sys.argv[1] in ("dict", "slots")
    contract(sys.argv[1] == "slots")
    if sys.argv[2] == "check":
        corpus(json.load(sys.stdin))
    else:
        assert sys.argv[2] == "allocation"
        allocation(sys.stdin.read())
