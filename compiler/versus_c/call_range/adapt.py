"""Temporary ordinary path after two wide blocks. No state persists across invocations."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path
from random import Random
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from versus_c.call_range import raw
from versus_c.call_range.measure import HERE, first
from versus_c.residue.series import Case, Study

SEED = 191291
GUARDED = """
static void dispatch(size_t n, size_t *a, size_t cap, size_t *out) {
    if (cap<n) { slow(n,a,cap,out); return; }
    int previous=0;
    for (size_t start=0; start<n; ) {
        size_t remain=n-start;
        size_t count=remain<256?remain:256;
        const size_t *src=a+start;
        size_t *dst=out+start;
        size_t flags=0;
        for (size_t j=0;j<count;++j) flags |= src[j];
        if (flags<=UINT32_C(MASK)) {
            previous=0;
            for (size_t j=0;j<count;++j) {
                uint32_t value=(uint32_t)(src[j] & UINT32_C(MASK));
                dst[j]=EXPRESSION;
            }
        } else {
            if (previous) count=remain<2304?remain:2304;
            previous=!previous;
            slow(count,a+start,count,dst);
        }
        start+=count;
    }
}
"""


@dataclass(frozen=True)
class Adaptive:
    text: str
    mode: str = "adapt"

    def generate(self):
        compiler = Compiler(raw.source(self.text))
        result = compiler.build(True) + raw.SLOW
        plan = raw.widest(compiler.fns["rule"])
        if not plan:
            return result + raw.ORDINARY + raw.ENTRY
        bits, proof = plan
        loop = GUARDED.replace("MASK", str(bits)).replace(
            "EXPRESSION", proof.render("value", "uint32_t")
        )
        return result + loop + raw.ENTRY


def inputs(rng, m, mask):
    samples = raw.vectors(rng, m, mask)
    for name in ("random", "bursts"):
        xs = samples["low"].copy()
        positions = (
            rng.sample(range(len(xs)), 8)
            if name == "random"
            else [256 * i + rng.randrange(256) for i in range(len(xs) // 256) if i % 10 < 2]
        )
        for i in positions:
            xs[i] = rng.randint(mask + 1, raw.last(m))
        samples[name] = xs
    return samples


def suite():
    rng = Random(SEED)
    cases = {}
    for m, expr in first().items():
        kernels = {k: v for k, v in raw.variants(m, expr).items() if k in ("c", "base", "block")}
        kernels["adapt"] = Adaptive(expr)
        mask = (1 << raw.HAND[m][-1]) - 1
        samples = {
            k: (xs, [raw.expected(m, x) for x in xs], 2048)
            for k, xs in inputs(rng, m, mask).items()
        }
        pairs = (("c", "c"), ("c", "adapt"), ("base", "adapt"), ("block", "adapt"))
        cases[m] = Case(kernels, samples, pairs, partial(raw.verify, m, mask))
    return Study(cases, SEED, 48)


def verdict():
    from versus_c.call_range.verdict import summary, select

    data = suite().replay(HERE / "adapt")
    peak = max(max(p, q) for rows in data.values() for _, _, _, p, q in rows)
    d = {k: summary(v) for k, v in data.items()}
    print("pairs", sum(map(len, data.values())), "peak", peak)
    for o in ("low", "rare", "spaced", "packed", "high", "random", "bursts"):
        for a, b in (("c", "c"), ("c", "adapt"), ("base", "adapt"), ("block", "adapt")):
            pairs = select(d, a, b, orders=[o])
            assert len(pairs) == 6
            print(
                o,
                a,
                b,
                *[
                    round(100 * (v - 1), 2)
                    for v in (
                        min(x for x, _ in pairs),
                        max(x for x, _ in pairs),
                        max(y for _, y in pairs),
                    )
                ],
            )
    dense = select(d, "block", "adapt", orders=["spaced", "high"])
    low = select(d, "base", "adapt", orders=["low", "rare"])
    print(
        "dense wins",
        sum(x < 1 for x, _ in dense),
        len(dense),
        "stable",
        sum(y < 1 for _, y in dense),
    )
    print("low and rare", max(x for x, _ in low) <= 0.90)
    eligible = {k[:3] for k, v in d.items() if k[-2:] == ("c", "adapt") and v[0] <= 1.10}
    joint = {k[:3] for k, v in d.items() if k[-2:] == ("base", "adapt") and v[0] <= 1.10} & eligible
    print(
        "C gate", len(eligible), "joint", len(joint), "general", len(joint) == 42 and peak <= 32768
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if sys.argv[1:] == ["--verdict"]:
        verdict()
    else:
        suite().cli(HERE / "adapt")
