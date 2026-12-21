"""Direct peer pairs for the selected word mode on the same inputs."""

from statistics import median

import word_time as wt
from runtime import HERE, cli, read
from compact_time import DRIVER, TASKS, read_time

MODES = ("c", "skip", "cpp", "rust", "goose", "llvm", "word")


class Study(wt.Study):
    def replay(self, root):
        groups = super().replay(root)
        refs = {
            (r["case"], r["tool"], r["mode"]): r["obj"]
            for r in read(HERE / "word_speed/builds.csv")
        }
        for r in read(root / "builds.csv"):
            assert r["obj"] == refs[r["case"], r["tool"], r["mode"]]
        return groups


def report(groups):
    print("pairs", sum(len(rows) for rows in groups.values()))
    scores = {}
    for mode in MODES:
        ratios = {
            k[:3]: read_time.ratios(rows) for k, rows in groups.items() if k[3] == mode
        }
        scores[mode] = {k: v[0] for k, v in ratios.items()}
        values = list(scores[mode].values())
        print(
            mode,
            read_time.band(values),
            round(100 * (median(values) - 1), 2),
            "within 110%",
            sum(x <= 1.1 for x in values),
            "all orders and halves faster",
            sum(max(x) < 1 for x in ratios.values()),
        )
        if mode == "word":
            for k, v in scores[mode].items():
                if abs(v - 1) > 0.05:
                    print("noise", k, round((v - 1) * 100, 2))
    print(
        "both C",
        sum(max(scores["c"][k], scores["skip"][k]) <= 1.10 for k in scores["c"]),
    )


if __name__ == "__main__":
    pairs = tuple((m, "word") for m in MODES)
    study = Study(
        {t: wt.ct.workload(t, MODES, pairs, wt.Kernel) for t in TASKS},
        201397,
        32,
        DRIVER,
    )
    cli(study, HERE / "word_peers", report)
