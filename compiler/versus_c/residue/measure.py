"""Reproduce the two-factor comparisons for B from #94."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from trials.pick.measure import samples
from trials.weave import measure as weave
from versus_c.residue.kernels import HERE, primary, verify
from versus_c.residue.series import Case, Study

PAIRS = (
    ("base", "choose"),
    ("joint", "both"),
    ("base", "joint"),
    ("choose", "both"),
    ("base", "both"),
    ("base", "omit"),
    ("choose", "omit_choose"),
    ("omit", "omit_choose"),
    *(
        ("c", m)
        for m in (
            "c",
            "checked",
            "hand",
            "base",
            "joint",
            "choose",
            "both",
            "cpp",
            "rust",
            "go",
            "goose",
        )
    ),
)


def experiment():
    samples_b = {
        order: (xs, ys, 1536)
        for (_, order), (xs, ys, _) in samples(modules=["B"], seed=weave.SEED, level=weave.level)
    }
    return Study({"B": Case(primary(), samples_b, PAIRS, verify)}, 191230, 40)


if __name__ == "__main__":
    experiment().cli(HERE / "native")
