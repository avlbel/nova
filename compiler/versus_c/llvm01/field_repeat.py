"""Confirm extreme C and LLVM comparisons and repeat all flagged self pairs."""

import os

import field_matrix as matrix
import fields_time as fields
from wide_repeat import RepeatChecks, levels, pct, runtime, worst

KINDS = (*fields.app.KINDS, *matrix.KINDS)


class Repeat(RepeatChecks):
    def cells(self):
        return sorted(set(super().cells()) | self.signals.keys())

    def summary(self, groups):
        super().summary(groups)
        for key, old in sorted(self.signals.items()):
            new = runtime.ratios(groups[key])
            print("signal", *key, pct(old[0]), pct(new[0]), list(map(pct, new[1:])))
        for key, rows in sorted(groups.items()):
            if key[3] == key[4]:
                score = runtime.ratios(rows)[0]
                if not 0.95 <= score <= 1.05:
                    print("noise", *key, pct(score))


class MatrixRepeat(Repeat, matrix.Matrix):
    pass


class ApplicationRepeat(Repeat, fields.Study):
    pass


def make(profile, kind):
    if kind in matrix.KINDS:
        parent = runtime.HERE / f"matrix_{kind}19"
        first = matrix.make(profile, kind)
        repeat = MatrixRepeat
        targets = ("solo0",)
    else:
        parent = runtime.HERE / f"fields_{kind}19"
        first = fields.make(profile, kind)
        repeat = ApplicationRepeat
        targets = ("solo0", "solo192")
    ratios = {k: runtime.ratios(v) for k, v in first.replay(parent).items()}
    test = repeat(first.cases, 201491 + KINDS.index(kind), 80, first.driver_bytes)
    test.kind, test.version, test.parent = kind, 19, parent
    test.signals = {
        k: r for k, r in ratios.items() if k[3] == k[4] and not 0.95 <= r[0] <= 1.05
    }
    test.selected = {}
    for target in targets:
        for mode in ("c", "llvm"):
            key = worst(ratios, target, mode)
            test.selected[key] = ratios[key]
    return test


if __name__ == "__main__":
    kind = os.environ["FIELDS"]
    with levels.profiles(fields.Solo) as profile:
        study = make(profile, kind)
        runtime.cli(study, runtime.HERE / f"field_repeat_{kind}19", study.summary)
