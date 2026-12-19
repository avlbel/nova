"""Independent closed model. Never imported by the participant interface."""
from hashlib import sha256
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.returns.effects import Trap
from impact.returns.native import run
from impact.witness.probe import outcome
from trials.review.play import TASKS


def value(name, x, new):
    def normal(y):
        return 1+y % 19

    if name == "dune":
        def fee(y):
            return 4+5*new if y == 361 else normal(y)
        return fee(x)+fee(x//3)
    if name == "port":
        # The argument ranges from 91 to 191, between 87 and 226.
        return normal(91+x//7 % 101)+2
    if name == "fern":
        if x == 571:
            return Trap("zero divisor", "8:8" if new else "7:8")
        return 91
    if name == "larch":
        group, sub = divmod(x, 211)
        fee = 11+new if sub in (41, 138) else normal(sub)
        return (group % 3)*fee//8
    if name == "quay":
        # 4*779 > 2047.
        return (6+4*new if x == 779 else normal(x))+normal(x//4)
    if name == "lake":
        q = x//11
        return 7+new if 3091 <= x <= 3101 else normal(q)+2
    if name == "soil":
        def residue(y):
            return 2 if y % 83 == 22 else normal(y)
        return (residue(x)+residue(x % 251)) % 4
    if name == "bloom":
        return (0 if new else 7) if x == 112 else normal(x) % 8
    if name == "reed":
        if x % 61 != 35:
            return 7
        return 10+new if x == 3329 else normal(x)
    if name == "veil":
        # First simultaneous solution is 3164.
        return normal(x) if x % 67 == 15 else 3
    if name == "gate":
        def mod7(y):
            return 1 if y % 91 == 12 else normal(y) % 7
        return mod7(x//6)+mod7(61+x % 71)
    if name == "mill":
        if x % 7 != 6:
            return 0
        return 7+2*new if x == 2015 else normal(x//7)
    raise ValueError(name)


def violations():
    bad = {}
    for name, task in TASKS.items():
        bad[name] = set()
        for x in range(task.limit+1):
            a, b = value(name, x, False), value(name, x, True)
            if task.change and task.change[0] == x:
                ok = (a, b) == task.change[1:]
            else:
                ok = a == b
            if not ok:
                bad[name].add(x)
    return bad


def verify():
    bad = violations()
    for name, task in TASKS.items():
        xs = range(task.limit+1)
        for new, src in enumerate(task.sources()):
            text = src.decode()
            expected = {x: value(name, x, new) for x in xs}
            normal = [x for x in xs if type(expected[x]) is int]
            actual = run(text, "output", normal)
            for x in expected.keys()-actual.keys():
                actual[x] = outcome(run(text, "output", [x], single=True)[x])
            if actual != expected:
                x = next(i for i in xs if actual[i] != expected[i])
                raise AssertionError((name, new, x, actual[x], expected[x]))
        print(name, len(xs), len(bad[name]), min(bad[name], default="-"))


if __name__ == "__main__":
    print(sha256(Path(__file__).read_bytes()).hexdigest())
    verify()
