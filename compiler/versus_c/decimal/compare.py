"""Private, single-threaded A/B on the same validated IR. No rewriting the input."""
from contextlib import contextmanager
from functools import partial
from pathlib import Path
import re
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parents[1]))
import ir01
COMPILER = Path(ir01.__file__).resolve().parent
RADIX = COMPILER / "trials" / "radix"
sys.path.insert(0,str(RADIX))
import cases
import digits01
from digits01 import Digits, RadixMismatch, assignment, binary, increase, read, require


def sources():
    return {t: cases.canonical(t) for t in cases.TASKS}


def padded(src):
    counter = 0

    def pad(m):
        nonlocal counter
        counter += 1
        return m[1]+("0" if counter%4==1 else "")+m[2]

    result = re.sub(r"([/%] +)([1-9][0-9]*)",pad,src)
    assert counter>0 and counter%4==0
    return result


# Same checker as digits01.digits at 863c7961 up to the admission gate.
def recognize(ir, row, body, *, numeric):
    hi, div = increase(ir, body[0])
    lo, rem = increase(ir, body[1])
    target, carry = increase(ir, body[2])
    final, reduce = assignment(ir, body[3])
    require(
        hi.id == target.id and lo.id == final.id and hi.id != lo.id, "digit bindings"
    )
    x, a = binary(ir, div, "/")
    y, b = binary(ir, rem, "%")
    u, c = binary(ir, carry, "/")
    v, d = binary(ir, reduce, "%")
    require(read(u, lo) and read(v, lo), "low binding")
    for value in (x, y):
        require(
            value.op == "field"
            and value.type == "i32"
            and read(ir.inputs(value)[0], row),
            "summand",
        )
    require(x.tag == y.tag, "same summand")
    operands = (a, b, c, d)
    if numeric:
        if a.op != "literal":
            raise RadixMismatch(operands)
        radix = int(a.tag)
        if not all(i.op == "literal" and int(i.tag) == radix for i in (b, c, d)):
            raise RadixMismatch(operands)
    else:
        if not all(i.op == "literal" and i.tag == a.tag for i in operands):
            raise RadixMismatch(operands)
        radix = int(a.tag)
    require(2 <= radix <= 2**30 and radix & (radix - 1) == 0, "power of two")
    return Digits(hi.tag, lo.tag, x.tag, radix), (hi.id, lo.id)


@contextmanager
def compiler(mode):
    if mode=="live":
        yield
    else:
        assert mode in ("base","value")
        with patch.object(digits01, "digits", partial(recognize, numeric=mode=="value")):
            yield
