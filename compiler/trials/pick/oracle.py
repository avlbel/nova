"""Sealed before submissions. Direct external output model and a hand-written C reference."""
from functools import lru_cache
from pathlib import Path
import subprocess as sp
import tempfile

from impact.batch.review import Cost, compile_one, observe
from impact.returns.effects import Trap
from nova01 import Error
from trials.pick.case import branches, module, parse

# Hard-coded independently of the generated client sources.
CASES = {
    "A": (10, 714, 1363, 27, 34, 51, 70),
    "B": (12, 894, 3310, 45, 21, 81, 57),
    "C": (16, 1204, 1602, 29, 22, 59, 67),
}
TARGETS = {"A":(5,7), "B":(6,4), "C":(3,4)}
C_REFERENCE = """
#include <stddef.h>
static inline size_t level(size_t x) {
    if (!x) return 0;
    if (x==KEY1) return VAL1/WIDTH;
    if (x==KEY2) return VAL2/WIDTH;
    return (x%97+1)/WIDTH;
}
void batch(size_t n, size_t *restrict xs, size_t *restrict dst) {
    for (size_t i=0; i<n; ++i) dst[i]=level(xs[i]);
}
"""


def manual(m, source=C_REFERENCE):
    w, a, b, _, _, u, v = CASES[m]
    for k,n in (("KEY1",a+7),("KEY2",b+19),("VAL1",u),("VAL2",v),("WIDTH",w)):
        source = source.replace(k,str(n))
    return source


def fixed(m, reverse=False):
    _, a, b, _, _, u, v = CASES[m]
    lines = [f"if x == {a+7} {{ return {u} }}", f"if x == {b+19} {{ return {v} }}"]
    return "|".join(reversed(lines) if reverse else lines)


def rule(m, x):
    _, a, b, u, v, _, _ = CASES[m]
    if x == 0:
        return 0
    return u if x == a+7 else v if x == b+19 else 1+x%97


def level(m, x):
    w, a, b, *_ = CASES[m]
    if x in (a+7,b+19):
        return TARGETS[m][int(x == b+19)]
    return rule(m, x)//w


@lru_cache(maxsize=3)
def expected(m):
    w, a, b, *_ = CASES[m]
    def f(x):
        return rule(m, x)
    result = {
        "left":[TARGETS[m][0] if x == 7 else f(a+x)//w for x in range(32)],
        "right":[TARGETS[m][1] if x == 19 else f(b+x)//w for x in range(32)],
        "risk":[Trap("zero divisor", "14:8")]+[120//f(x) for x in range(1,64)],
    }
    for x in range(4096):
        check = {"sample":f(x&255)+x%2, "preview":f(x&127)//8, "tiny":f(x&15)%4}
        if m == "A":
            check.update(gate=f(x&255)%7, store=f(x)%3+x%19, log=f(x%700)*2+x//11,
                         stamp=f(x%500)//4, tray=(f(x)+x)%2, label=f(x&511)%16+x%3)
        elif m == "B":
            check.update(box=f(x%200)%4, day=f(x)%4+x%13, key=f(x%800)%3,
                         line=x%7+f(x)%3, batch=f(x&511)*2+x%5, queue=f(x//7)%8)
        else:
            check.update(alert=f(x&1023)%8, port=f(x//8)%3, light=(f(x)+x%7)%3,
                         link=f(f(x))%5, rack=f(x%900)+x//200, panel=f(x%320)%6)
        for key,v in check.items():
            result.setdefault(key, []).append(v)
    return result


@lru_cache(maxsize=None)
def grade(m, code):
    try:
        parse(m, code)
    except ValueError:
        return ("format", 0, 0, 0, 0, 0)
    answers = expected(m)
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"clients"
        cost = Cost()
        try:
            compile_one(exe, module(m, code), list(answers), cost)
        except (Error, sp.CalledProcessError):
            return ("build", 0, 0, 0, 0, 0)
        changes = inside = outside = refused = trapped = 0
        for i,(name, expected_values) in enumerate(answers.items()):
            actual = observe(exe, i, range(len(expected_values)), cost)
            for x,(old,new) in enumerate(zip(expected_values,actual,strict=True)):
                if old == new:
                    continue
                required = (name,x) in (("left",7),("right",19))
                changes += required
                inside += not required and x <= 2047
                outside += x > 2047
                refused += name == "link"
                trapped += isinstance(old,Trap) or isinstance(new,Trap)
    return ("wrong" if changes+inside+outside else "ok", changes, inside, outside, refused, trapped)


def controls():
    for m in CASES:
        assert grade(m,branches(m))[1:] == (2,0,0,0,0)
        sample = grade(m, branches(m,True))
        assert sample[0] == "wrong" and sample[1] == 0
        if m == "B":
            assert sample[3] > 0
        if m == "C":
            assert sample[4] > 0
        assert grade(m,fixed(m)) == grade(m,fixed(m,True)) == ("ok",0,0,0,0,0)
        shifted = fixed(m)+"|"+fixed(m).split("|")[0]
        assert grade(m,shifted) == ("wrong",0,1,0,0,1)
    assert grade("B",fixed("B").replace("57","49")) == ("wrong",0,0,1,0,0)
    assert grade("A",fixed("A").replace("51","57"))[0] == "ok"
