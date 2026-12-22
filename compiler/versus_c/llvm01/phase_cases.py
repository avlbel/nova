"""Change the phase among complete periods without changing the final seven edges."""

from array import array

from versus_c.llvm01 import varied_cases as vc
from versus_c.llvm01.placement import GAPS
from versus_c.llvm01.unroll_matrix import crossed

ORDERS = (*(f"4096-phase{p}" for p in range(7)), "4096-regular")
PEERS = ("cpp", "rust", "goose", "llvm")
MODES = ("c", *PEERS, "current", "quad")


def samples():
    cases = {}
    for p, label in enumerate(ORDERS):
        stock = vc.LOW
        x = array("Q", [vc.word(0, stock)])
        for i in range(4095):
            if i < 4088 and i % 8 == p:
                stock = vc.HIGH if stock == vc.LOW else vc.LOW
            x.append(vc.word(i + 1, stock))
        y = vc.model("adjacent", x)
        assert y[0] == 511 and y[1:512] == x[p:4088:8] and y[512:] == x[511:]
        cases[label] = x, y, 512
    assert cases[ORDERS[-1]][0] == dict(vc.inputs("adjacent", 4096, 1))["regular"]
    return cases


def comparisons():
    yield from crossed("current")
    yield from crossed("quad")
    for j in GAPS:
        yield f"current{j}", f"quad{j}"
        for m in ("c", "current", "quad"):
            yield f"{m}{j}", f"{m}{j}"
        for m in PEERS:
            yield f"{m}{j}", f"quad{j}"
