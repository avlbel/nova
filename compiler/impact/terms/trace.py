"""A change in a producer, a widening range and a rewired relay."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.terms.registry import Version, dump, packet
from trials.tasks import render

MODES = ("full", "link", "exact")


def manifest(high=2047, n=18):
    return dict(
        target="rule",
        checks=[dict(entry=f"read{i}", lo=0, hi=high if i == 0 else 2047) for i in range(n)],
    )


def pair(before, after, offset=0):
    def source(body):
        route = "return rule(x)" if not offset else "return bridge(x)"
        extra = dict(bridge=f"return rule(x % 4096 + {offset})") if offset else {}
        clients = {f"read{i}": f"return relay(x) % 2 + {i}" for i in range(19)}
        return render(dict(rule=body, relay=route, **extra, **clients)).encode()

    return source(before), source(after)


def steps():
    old = "return x"
    late = "if x == 2048 { return 1 }\nreturn x"
    fix = "return x + 2"
    a, b, c = map(dump, (manifest(), manifest(2048), manifest(2048, 19)))
    first = pair(old, late)
    yield "register", a, first, {}
    yield "same", a, first, {}
    yield "widen", b, first, {0: 2048}
    yield "repair", b, pair(old, fix), {}
    yield "graph", b, pair(old, late, 1), {i: 2047 for i in range(18)}
    yield "repair2", b, pair(old, fix, 1), {}
    yield "add", c, pair(old, fix, 1), {}
    yield "base", c, pair("return x + 1", fix, 1), {i: None for i in range(19)}
    yield "next", c, pair(fix, "return x + 4", 1), {}
    yield "repeat", c, pair(fix, "return x + 4", 1), {}


def confirm(step, code, report):
    name, _, _, errors = step
    assert code == int(bool(errors)), (name, code, report.get("reason"))
    for i, check in enumerate(report["checks"]):
        assert check["entry"] == f"read{i}"
        if i not in errors:
            assert check["status"] == "matches-on-domain"
        else:
            assert check["status"] == "violation"
            x = errors[i]
            n = int(check["hi"]) + 1 if x is None else 1
            assert check["other_count"] == n
            for j, item in enumerate(check["examples"]):
                query = j if x is None else x
                before = (j + 2) % 2 if x is None else 0
                assert item == dict(x=str(query), before=str(before + i), after=str(1 - before + i))


def transmissions(mode):
    previous = None
    for name, text, *_ in steps():
        v = Version(text)
        msg = packet(v, None if mode == "full" else previous)
        yield name, v, msg
        previous = v
