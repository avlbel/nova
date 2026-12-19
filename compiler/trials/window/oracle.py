"""Independent model of the twelve protected outputs. Disclosed after submission."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.returns.effects import Trap
from impact.returns.native import run
from impact.witness.probe import outcome
from trials.window.play import TASKS


def value(name, x, new):
    def fee(y):
        return 12+3*new if y == 157 else 1+y % 11

    if name in ("ash", "birch"):
        base = 2*fee(x)
        return base+fee(x//5) % (9 if name == "ash" else 3)
    if name in ("cape", "delta"):
        q, r = divmod(x, 203)
        v = fee(r)
        if name == "cape":
            return v % 3+q % 5
        return (v+q % 5)//17
    if name == "ember":
        if new and x == 157:
            return Trap("zero divisor", "8:13")
        return 91//fee(x)+x % 4
    if name == "frost":
        return fee(x) if x < 163 else 0
    if name in ("grain", "hazel"):
        day, slot = divmod(x, 17)
        return (slot+1)*(fee(day) % (3 if name == "grain" else 5))
    if name == "ink":
        return fee(x-932) if 932 <= x < 1165 else 7
    if name == "jade":
        ix = x % 233
        return 7 if ix == 157 else ix % 11+1
    if name in ("knoll", "lime"):
        if x % 6 != 5:
            return 0
        v = fee(x//6)
        return v % 5 if name == "knoll" else v//3
    raise KeyError(name)


def violations():
    bad = {}
    for name, task in TASKS.items():
        bad[name] = set()
        for x in range(task.limit+1):
            pair = value(name, x, 0), value(name, x, 1)
            if task.change and task.change[0] == x:
                ok = pair == task.change[1:]
            else:
                ok = pair[0] == pair[1]
            if not ok:
                bad[name].add(x)
    return bad


def verify():
    bad = violations()
    for name, task in TASKS.items():
        for new, src in enumerate(task.sources()):
            text = src.decode()
            expected = {x: value(name, x, new) for x in range(task.limit+1)}
            normal = [x for x in expected if type(expected[x]) is int]
            actual = run(text, "output", normal)
            for x in expected.keys()-actual.keys():
                actual[x] = outcome(run(text, "output", [x], single=True)[x])
            if actual != expected:
                x = next(i for i in expected if actual[i] != expected[i])
                raise AssertionError((name, new, x, actual[x], expected[x]))
        print(name, task.limit+1, len(bad[name]), min(bad[name], default="-"))


if __name__ == "__main__":
    verify()
