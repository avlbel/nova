"""An isolated adapter for a fixed loop over ordinary, disjoint machine-word arrays."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.why.measure import LOOP
from nova01 import Compiler
from trials.blind.case import checked_expression
from trials.repair.native import invoke
from versus_c.call_range.measure import HERE, first
from versus_c.call_range.width import bound
from versus_c.residue.kernels import traps
from versus_c.residue.series import Study, Case

SEED = 191290
TOP = 2**64 - 1
BLOCK = 256
SITES = {"A": "2:8", "B": "2:8", "C": "2:9"}


def source(expr):
    checked_expression("A", expr)
    return "fn rule(x: usize) -> usize {\nreturn " + expr + "\n}\n" + LOOP


def widest(fn):
    for k in range(32, 0, -1):
        mask = (1 << k) - 1
        proof = bound(fn, (0, mask))
        if proof:
            return mask, proof
    return None


SLOW = """
static void slow(size_t n, size_t *a, size_t cap, size_t *out) {
    Array_0_usize xs={.data=a,.len=n}, ys={.data=out,.len=cap};
    if (fn_classes(&xs, &ys) != n) abort();
}
"""
ORDINARY = """
static void dispatch(size_t n, size_t *a, size_t cap, size_t *out) {
    slow(n,a,cap,out);
}
"""
GUARDED = """
static void dispatch(size_t n, size_t *a, size_t cap, size_t *out) {
    if (cap<n) { slow(n,a,cap,out); return; }
    for (size_t start=0; start<n; ) {
        size_t count=COUNT;
        const size_t *src=a+start;
        size_t *dst=out+start;
        size_t flags=0;
        for (size_t j=0;j<count;++j) flags |= src[j];
        if (flags<=UINT32_C(MASK)) {
            for (size_t j=0;j<count;++j) {
                uint32_t value=(uint32_t)(src[j] & UINT32_C(MASK));
                dst[j]=EXPRESSION;
            }
        } else {
            slow(count,a+start,count,dst);
        }
        start+=count;
    }
}
"""
ENTRY = """
void batch(size_t n, size_t *a, size_t *out) {
    dispatch(n,a,n,out);
}
"""


def automatic(expr, mode):
    if mode not in ("base", "block", "whole"):
        raise ValueError(mode)
    c = Compiler(source(expr))
    result = c.build(True) + SLOW
    plan = widest(c.fns["rule"]) if mode != "base" else None
    if not plan:
        return result + ORDINARY + ENTRY
    bits, proof = plan
    length = "n-start" if mode == "whole" else f"(n-start<{BLOCK}?n-start:{BLOCK})"
    guarded = (
        GUARDED.replace("COUNT", length)
        .replace("MASK", str(bits))
        .replace("EXPRESSION", proof.render("value", "uint32_t"))
    )
    return result + guarded + ENTRY


# Independently written full-word C. Each arithmetic failure in one task
# has the same source position, including the two checks in task B.
MANUAL = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
static void checked(size_t n, const size_t *a, size_t cap, size_t *out) {
    for (size_t i=0;i<n;++i) {
        size_t x=a[i];
        if (FAILS) {
            fputs("SITE: Nova trap: overflow\n",stderr);
            abort();
        }
        size_t v=BODY;
        if (i>=cap) {
            fputs("7:9: Nova trap: index out of range\n",stderr);
            abort();
        }
        out[i]=v;
    }
}
"""
BLOCKED = """
static void dispatch(size_t n, size_t *a, size_t cap, size_t *out) {
    if (cap<n) { checked(n,a,cap,out); return; }
    for (size_t i=0;i<n;) {
        size_t end=n-i<256?n:i+256;
        size_t u=0;
        for (size_t j=i;j<end;++j) u |= a[j];
        if (u>UINT32_C(LIMIT)) {
            checked(end-i,a+i,end-i,out+i);
        } else {
            for (size_t j=i;j<end;++j) {
                uint32_t x=(uint32_t)(a[j] & UINT32_C(LIMIT));
                out[j]=FAST;
            }
        }
        i=end;
    }
}
"""
HAND = {
    "A": ("(x & ~(size_t)504)>SIZE_MAX-32768", "(x & ~(size_t)504)+32768", "(x & ~504u)+32768", 31),
    "B": ("x>(SIZE_MAX-9)/37", "x*37+9", "x*37+9", 26),
    "C": ("x>SIZE_MAX-23", "((x+23)/24)*24", "((x+23)/24)*24", 31),
}


def manual(m, mode):
    condition, body, fast, k = HAND[m]
    text = MANUAL.replace("SITE", SITES[m]).replace("FAILS", condition).replace("BODY", body)
    if mode == "hand_block":
        text += BLOCKED.replace("LIMIT", str((1 << k) - 1)).replace("FAST", fast)
    else:
        text += ORDINARY.replace("slow(", "checked(")
    return text + ('extern "C" ' if mode == "cpp" else "") + ENTRY


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str

    def generate(self):
        if self.mode in ("base", "block", "whole"):
            return automatic(self.text, self.mode)
        return self.text


def variants(m, expr):
    return {
        **{k: Kernel(manual(m, k), k) for k in ("c", "cpp", "hand_block")},
        **{k: Kernel(expr, k) for k in ("base", "block", "whole")},
    }


def last(m, top=TOP):
    return {"A": top - 32768, "B": (top - 9) // 37, "C": top - 23}[m]


def expected(m, x):
    if m == "A":
        return x - (x % 512) + x % 8 + 32768
    if m == "B":
        return 9 + 37 * x
    assert m == "C"
    return -(-x // 24) * 24


def vectors(rng, m, mask):
    n = 32768
    low = [rng.randrange(mask + 1) for _ in range(n)]
    high = [rng.randint(mask + 1, last(m)) for _ in range(n)]
    low[:4] = [0, 1, mask - 1, mask]
    high[:4] = [mask + 1, mask + 2, last(m) - 1, last(m)]
    rare = low.copy()
    rare[::4096] = high[: n // 4096]
    spaced = low.copy()
    spaced[::8] = high[: n // 8]
    packed = spaced[::8] + [x for i, x in enumerate(spaced) if i % 8]
    assert sorted(packed) == sorted(spaced)
    return dict(low=low, rare=rare, spaced=spaced, packed=packed, high=high)


def verify(m, mask, exe, kernel):
    end = last(m)
    for xs in ([], [0], [1], [end], [0, mask, mask + 1, end - 1, end], list(range(1025))):
        assert invoke(exe, xs)[0] == [expected(m, x) for x in xs]
    for i in (0, 255, 256, 257, 512):
        traps(exe, [1] * i + [end + 1, TOP], SITES[m])


def suite():
    rng = Random(SEED)
    cases = {}
    for m, expr in first().items():
        kernels = variants(m, expr)
        c = Compiler(source(expr))
        c.build(True)
        mask, _ = widest(c.fns["rule"])
        assert mask == (1 << HAND[m][-1]) - 1
        pairs = tuple(("c", k) for k in kernels) + (
            ("base", "whole"),
            ("base", "block"),
            ("hand_block", "block"),
        )
        samples = {
            k: (xs, [expected(m, x) for x in xs], 4096) for k, xs in vectors(rng, m, mask).items()
        }
        cases[m] = Case(kernels, samples, pairs, partial(verify, m, mask))
    return Study(cases, SEED, 40)


if __name__ == "__main__":
    suite().cli(HERE / "raw")
