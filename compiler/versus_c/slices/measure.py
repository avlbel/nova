"""Preserve each submitted module. Compare the optional lowering with both baselines."""

from dataclasses import dataclass
from functools import partial
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from nova01 import Compiler
from trials.fields.measure import final_programs, samples, source
from trials.fields.oracle import DATA, level, manual
from trials.pick.programs import BRIDGE
from trials.repair.native import invoke
from versus_c.residue.kernels import traps
from versus_c.residue.series import Case, Study
from versus_c.slices.lower import Experiment, MAX

HERE = Path(__file__).resolve().parent
# Four submitted expressions keep *all* high bits. They are only equivalent to
# the manual C on the assignment's input domain.
HIGH = {"A1_A", "B1_D", "B1_F", "B1_J"}


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str
    name: str

    def generate(self):
        if self.mode == "c":
            return self.text
        if self.mode == "base":
            return Compiler(self.text).build(True) + BRIDGE
        comp = Experiment(self.text)
        code = comp.build(True)
        offset, mask, *_ = DATA[self.name[:2]]
        if self.name in HIGH:
            mask |= MAX ^ 4095
        assert comp.joins and (comp.joins[-1].offset, comp.joins[-1].mask) == (offset, mask)
        return code + BRIDGE


def verify(m, exe, kernel):
    for xs in (
        [],
        [0],
        [4095],
        [0, 1, 7, 8, 15, 16, 255, 256, 511, 512, 1023, 2048] * 3,
        list(range(4096)),
    ):
        assert invoke(exe, xs)[0] == [level(m, x) for x in xs]
    if kernel.mode == "c":
        return
    high = kernel.name in HIGH
    last = MAX - 4096 if high else MAX
    rng = Random(191257)
    xs = [4096, 2**32 - 1, 2**32, 2**63, last - 1, last]
    xs += [rng.randint(0, last) for _ in range(4096)]
    assert invoke(exe, xs)[0] == [level(m, x) + (x // 4096 * 4096 if high else 0) for x in xs]
    if high:
        for xs in ([last + 1], [MAX], [last, 0, MAX], [last + 1, MAX], [MAX, last + 1]):
            traps(exe, xs, "2:8")


def suite():
    cases = {}
    inputs = dict(samples())
    for name, args in final_programs()[0].items():
        m, mode, code = args
        if mode != "nova":
            continue
        key = name.removeprefix("nova_")
        kernels = {"c": Kernel(manual(m), "c", key)}
        for variant in ("base", "mask"):
            kernels[variant] = Kernel(source(*args), variant, key)
        data = {o: (xs, ys, 8192) for (k, o), (xs, ys, _) in inputs.items() if k == m}
        cases[key] = Case(kernels, data, (("base", "mask"), ("c", "mask")), partial(verify, m))
    assert len(cases) == 13 and HIGH <= cases.keys()
    return Study(cases, 191256, 36)


if __name__ == "__main__":
    suite().cli(HERE / "native")
