"""Hold length, output footprint and value counts fixed while changing repetition."""

from dataclasses import replace
from pathlib import Path
from random import Random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from trials.pick.programs import DRIVER
from versus_c.residue.kernels import HERE
from versus_c.residue.series import Case, Study
from versus_c.residue import transfer

PAIRS = (
    ("base", "choose"),
    ("base", "shift"),
    ("base", "shift_joint"),
    ("choose", "shift"),
    ("shift", "shift_joint"),
    ("both", "shift_joint"),
    ("c", "c"),
    ("c", "base"),
    ("c", "choose"),
    ("c", "shift_joint"),
)


def sequences(first):
    rng = Random(191232)
    varied = list(first)
    for _ in range(7):
        block = sorted(first)
        rng.shuffle(block)
        varied.extend(block)
    return dict(repeat=first * 8, varied=varied)


def experiment():
    previous = transfer.experiment()
    first = previous.cases["B"].samples["random"][0]
    data = sequences(first)
    cases = {}
    for name in ("B", "half", "high"):
        old = previous.cases[name]
        inputs = {
            order: (xs, list(map(transfer.FORMULAS[name].compute, xs)), 144)
            for order, xs in data.items()
        }
        kernels = {
            mode: replace(old.kernels["base"], mode=mode)
            for mode in ("base", "choose", "both", "shift", "shift_joint")
        }
        kernels["c"] = old.kernels["c"]
        cases[name] = Case(kernels, inputs, PAIRS, old.verify)
    return Study(cases, 191233, 32, large_driver())


def large_driver():
    raw = DRIVER.read_bytes()
    assert raw.count(b"n > 32768") == 1
    return raw.replace(b"n > 32768", b"n > 262144")


if __name__ == "__main__":
    experiment().cli(HERE / "cycle")
