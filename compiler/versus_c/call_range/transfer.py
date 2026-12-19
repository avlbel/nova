"""Matched narrow vs word arithmetic with the same validated input record."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.fields.measure import ORDERS
from versus_c.call_range.measure import BRIDGE, HERE, driver, Kernel, manual, nova, verify
from versus_c.call_range.width import WordCompiler, NarrowCompiler
from versus_c.residue.series import Study, Case

SEED = 191288
TASKS = {
    "ceil24": (24575, "(x + 23) / 24 * 24", lambda x: -(-x // 24) * 24),
    "clock": (60479, "x / 60 * 100 + x % 60", lambda x: x + 40 * (x // 60)),
    "tone": (65535, "(x * 255 + 32767) / 65535", lambda x: (x + 128) // 257),
    "pages": (36000, "(x * 37 + 9) / 1000", lambda x: divmod(x * 37 + 9, 1000)[0]),
    "skew": (51008, "x % 97 * 509 + x / 97", lambda x: x // 97 + (x - 97 * (x // 97)) * 509),
    "align": (32767, "(x + 63) / 64 * 64", lambda x: (x + 63) & ~63),
}


def control(expr, high, width, cpp=False):
    bits = (1 << high.bit_length()) - 1
    text = manual(expr, cpp)
    original = "size_t x=a[i].f_word;"
    assert text.count(original) == 1
    return "#include <stdint.h>\n" + text.replace(
        original, f"{width} x=({width})(a[i].f_word & {bits});"
    )


@dataclass(frozen=True)
class Specialized:
    text: str
    mode: str

    def generate(self):
        if self.mode == "wide_c":
            return self.text
        c = (WordCompiler if self.mode == "word" else NarrowCompiler)(self.text)
        result = c.build(True)
        assert len(c.inlined) == 1 and len(c.uses) == 1
        return result + BRIDGE


def vectors(rng, high):
    forced = {0, 1, high - 1, high}
    for d in (24, 60, 64, 97, 257, 1000):
        forced.update([d - 1, d, d + 1])
    while len(forced) < 4096:
        forced.add(rng.randint(0, high))
    xs = sorted(forced)
    parts = [rng.sample(xs, len(xs)) for _ in range(8)]
    all_values = sum(parts, [])
    return dict(zip(ORDERS, (parts[0] * 8, all_values, sorted(all_values)), strict=True))


def suite():
    rng = Random(SEED)
    cases = {}
    for key, (high, expr, expected) in TASKS.items():
        src = nova(expr, high)
        kernels = {
            "c": Kernel(control(expr, high, "uint32_t"), "c"),
            "cpp": Kernel(control(expr, high, "uint32_t", True), "cpp"),
            "wide_c": Specialized(control(expr, high, "size_t"), "wide_c"),
            "project": Kernel(src, "project"),
            "word": Specialized(src, "word"),
            "narrow": Specialized(src, "narrow"),
        }
        pairs = tuple(("c", k) for k in kernels) + (("project", "narrow"), ("word", "narrow"))
        samples = {k: (xs, [expected(x) for x in xs], 4096) for k, xs in vectors(rng, high).items()}
        cases[key] = Case(kernels, samples, pairs, partial(verify, high, expected))
    return Study(cases, SEED, 60, driver())


if __name__ == "__main__":
    suite().cli(HERE / "transfer")
