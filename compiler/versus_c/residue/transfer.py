"""Transfer the same range proof to different programs, code shapes and array lengths."""

from dataclasses import dataclass
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from trials.pick.measure import samples
from trials.repair.native import invoke
from trials.weave import measure as weave
from versus_c.residue.kernels import HERE, Kernel, LIMIT, traps
from versus_c.residue.series import Case, Study

PAIRS = (
    ("c", "c"),
    ("base", "choose"),
    ("base", "offset"),
    ("base", "flag"),
    ("choose", "offset"),
    ("base", "united"),
    ("c", "base"),
    ("c", "offset"),
    ("c", "united"),
)


@dataclass(frozen=True)
class Formula:
    scale: int
    bias: int
    period: int
    shift: int
    divisor: int
    origin: int

    @property
    def expression(self):
        value = "x" if self.scale == 1 and not self.bias else f"(x * {self.scale} + {self.bias})"
        return f"{self.origin} + ({value} % {self.period} + {self.shift}) % {self.divisor}"

    def compute(self, x):
        intermediate = x * self.scale + self.bias
        if not 0 <= intermediate <= LIMIT:
            raise OverflowError
        residue = divmod(intermediate, self.period)[1]
        return self.origin + divmod(residue + self.shift, self.divisor)[1]

    def verify(self, exe, kernel):
        last = (LIMIT - self.bias) // self.scale
        for xs in (
            [],
            [0],
            [1],
            [4095],
            list(range(4096)),
            [last, last - 1, last - 2, 2**32 - 1, 2**32, 0],
        ):
            assert invoke(exe, xs)[0] == list(map(self.compute, xs))
        if last < LIMIT and kernel.mode != "c":
            for xs in ([last + 1], [LIMIT], [last, 0, LIMIT], [last + 1, LIMIT]):
                traps(exe, xs, kernel.site)


FORMULAS = {
    "A": Formula(1, 0, 29, 51, 60, 256),
    "B": Formula(3, 2, 43, 76, 84, 512),
    "half": Formula(7, 1, 101, 77, 127, 13),
    "rare": Formula(1, 0, 251, 256, 257, 3),
    "high": Formula(11, 8, 91, 164, 97, 0),
    "wide": Formula(3, 2, 127, 75, 53, 4),
}


def kernels(name, f, apps):
    if name in ("A", "B"):
        # Full submitted programs, including callers not in the timed path.
        nova = weave.source(*apps["nova_" + name + "_B"])
        manual = weave.source(*apps["c_" + name])
    else:
        loop = weave.source(*apps["nova_B_B"]).split("fn classes(", 1)[1]
        nova = "fn rule(x: usize) -> usize {\nreturn " + f.expression + "\n}\nfn classes(" + loop
        manual = """#include <stddef.h>
void batch(size_t n, size_t *restrict xs, size_t *restrict dst) {
    for (size_t i=0; i<n; ++i) {
        size_t x=xs[i];
        dst[i]=FORMULA;
    }
}
""".replace("FORMULA", f.expression)
    assert ("return " + f.expression + "\n") in nova and f.expression in manual
    site = "2:" + str(nova.splitlines()[1].index("x") + 1)
    result = {
        mode: Kernel(nova, mode, int(name != "wide"), int(f.scale != 1), site)
        for mode in ("base", "choose", "offset", "flag", "united")
    }
    result["c"] = Kernel(manual, "c")
    if name == "wide":
        assert all(
            result["base"].generate() == result[m].generate() for m in ("choose", "offset", "flag")
        )
    return result


def experiment():
    apps, _ = weave.final_programs()
    cases = {}
    for name, f in FORMULAS.items():
        data = {}
        for (_, order), (xs, ys, _) in samples(
            modules=[name], seed=weave.SEED, level=lambda m, x: f.compute(x)
        ):
            if name in ("A", "B"):
                assert ys == [weave.level(name, x) for x in xs]
            data[order] = (xs, ys, 1024)
        xs, ys, _ = data["random"]
        data["short"] = (xs[:31], ys[:31], 262144)
        cases[name] = Case(kernels(name, f, apps), data, PAIRS, f.verify)
    return Study(cases, 191231, 32)


if __name__ == "__main__":
    experiment().cli(HERE / "transfer")
