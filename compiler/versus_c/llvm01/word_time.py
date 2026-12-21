"""Cross the loop-unroll choice with whole-record loads and stores."""

from statistics import median

import runtime
import compact_time as ct
from versus_c.llvm01 import record_word

MODES = record_word.MODES
CANDIDATES = MODES[2:]
SEED = 201394


class Kernel(ct.Kernel):
    @property
    def backend(self):
        return "llvm" if self.mode in MODES else self.mode

    def generate(self):
        if self.mode in MODES:
            return record_word.lower(self.text, self.mode)
        return super().generate()


def maker(task, mode):
    return Kernel(ct.source(mode), mode)


def workload(task):
    modes = ct.MODES + MODES[1:]
    pairs = tuple(
        (a, b) for a in ("llvm", "both", "c", "gcc", "clang") for b in CANDIDATES
    )
    pairs += tuple(
        (a, "combined") for a in ("skip", "cpp", "rust", "goose", "single", "word")
    )
    pairs += (("single", "word"), ("llvm", "both"), ("c", "both"))
    pairs += tuple((m, m) for m in ("c", "llvm", "combined"))
    return ct.workload(task, modes, pairs, Kernel)


class Study(ct.Study):
    def replay(self, root):
        groups = super().replay(root)
        old = runtime.HERE / "cursor_speed"
        assert (root / "inputs.csv").read_bytes() == (old / "inputs.csv").read_bytes()
        refs = {
            (r["case"], r["tool"], r["mode"]): r["obj"]
            for r in runtime.read(old / "builds.csv")
        }
        for r in runtime.read(root / "builds.csv"):
            if r["mode"] not in CANDIDATES:
                assert r["obj"] == refs[r["case"], r["tool"], r["mode"]]
        return groups


def report(groups):
    ratios = ct.read_time.ratios
    ct.read_time.report(
        groups, orders=ct.ORDERS, candidates=dict.fromkeys(ct.TASKS, CANDIDATES)
    )
    for m in CANDIDATES:
        rows = [ratios(v) for k, v in groups.items() if k[3:] == ("llvm", m)]
        print(
            m,
            "10% faster",
            sum(x[0] <= 0.90 for x in rows),
            "robust direction",
            sum(max(x) < 1 for x in rows),
        )
        for a in ("llvm", "both", "c"):
            pair = {k: ratios(v)[0] for k, v in groups.items() if k[3:] == (a, m)}
            worst = max(pair, key=pair.get)
            print(
                a,
                m,
                "worst",
                worst[:3],
                round((pair[worst] - 1) * 100, 2),
                "median",
                round((median(pair.values()) - 1) * 100, 2),
            )
    for k, g in sorted(groups.items()):
        r = ratios(g)[0]
        if k[3] == k[4] and abs(r - 1) > 0.05:
            print("noise", k, round((r - 1) * 100, 2))


if __name__ == "__main__":
    study = Study({t: workload(t) for t in ct.TASKS}, SEED, 32, ct.DRIVER)
    runtime.cli(study, runtime.HERE / "word_speed", report)
