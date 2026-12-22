"""Inputs and paired contrasts for the fixed-driver placement experiment."""

from array import array
from statistics import median

from versus_c.llvm01 import varied_cases as vc
from versus_c.llvm01.placement import GAPS

NAMES = ("solo", "one", "two")
SLOTS = range(8)
PEERS = ("cpp", "rust", "goose", "llvm", "current", "quad")


def address(i):
    assert i in SLOTS
    return 0x18A0 + 32 * i


def padding(i, offset):
    # The unaligned end of the preceding code is 0x1850. With 32-byte
    # alignment the section starts at 0x1860 before adding any padding.
    gap = address(i) - 0x1860 - offset
    assert gap >= 0 and gap % 32 == 0
    return gap


def samples(include_previous):
    result = {}
    for n in (257, 4097, 513, 8193):
        old = n in (257, 4097)
        if old and not include_previous:
            continue
        for phase in range(1 if old else 8):
            # The number of transitions before row i is floor((i+7-phase)/8).
            x = array(
                "Q",
                (
                    vc.word(i, vc.HIGH if ((i + 7 - phase) // 8) % 2 else vc.LOW)
                    for i in range(n)
                ),
            )
            y = vc.model("adjacent", x)
            count = (n - 1) // 8
            assert y[0] == count and y[1 : count + 1] == x[phase : n - 1 : 8]
            assert y[count + 1 :] == x[count:]
            result[f"{n}-phase{phase}"] = x, y, 2097152 // (n - 1)
    return result


def contrasts():
    for name in NAMES:
        for i in SLOTS[::2]:
            yield "step", f"{name}{i}", f"{name}{i + 1}"
        for i in SLOTS[2:]:
            yield "same", f"{name}{i % 2}", f"{name}{i}"
    for i in SLOTS:
        for name in NAMES[1:]:
            yield "neighbors", f"solo{i}", f"{name}{i}"
        yield "self", f"solo{i}", f"solo{i}"


def geometry():
    for _, a, b in contrasts():
        yield a, b


def external():
    for i in SLOTS:
        candidate = f"solo{i}"
        for j in GAPS:
            yield f"c{j}", candidate
        for name in PEERS:
            yield name, candidate
        yield candidate, candidate
    for j in GAPS:
        yield f"c{j}", f"c{j}"


def phase_pass(scores):
    assert len(scores) == 4
    return median(v[0] for v in scores) >= 1.10 and sum(min(v) > 1 for v in scores) >= 3


def exception(first, second):
    return (min(first[0], second[0]) > 1.10 and min(*first, *second) > 1) or (
        max(first[0], second[0]) < 0.90 and max(*first, *second) < 1
    )
