"""Neighboring lengths isolate division by a power of two in indirect reads."""

from array import array
from random import Random

import spread as s
import runtime
from versus_c.pipeline.report import ratios

SEED = 201312
CENTERS = (4096, 8192)
PAIRS = (
    ("fast", "fast"),
    ("goose", "fast"),
    ("tuned", "fast"),
    ("mask", "fast"),
    ("tuned", "mask"),
    ("goose", "mask"),
)


def masked(task):
    text = s.code(task, "tuned")
    prefix, rest = text.split("    size_t factor =")
    loop = rest[rest.index("    for (") :]
    special = loop.replace("rem64(x,n,factor)", "(x & (n-1))").replace(
        "rem64(y,n,factor)", "(y & (n-1))"
    )
    assert "factor" not in special
    return (
        prefix + "    if (!(n & (n-1))) {\n" + special + "\n    size_t factor =" + rest
    )


def case(task):
    base = s.workload(task)
    kernels = {m: base.kernels[m] for m in ("fast", "tuned", "goose")}
    kernels["mask"] = s.rk.Kernel(masked(task), "mask")
    rng = Random(SEED)
    values = [rng.getrandbits(64) for _ in range(max(CENTERS) + 1)]
    samples = {}
    for center in CENTERS:
        for n in range(center - 1, center + 2):
            xs = array("Q", values[:n])
            samples[str(n)] = xs, [s.model(task, xs)], 256 if task == "gather" else 128
    return s.rk.Case(kernels, samples, PAIRS, base.verify)


def report(groups):
    passed = 0
    print("pairs", sum(map(len, groups.values())))
    for task in s.INDIRECT:
        for tool in s.TOOLCHAINS:
            for center in CENTERS:

                def changes(a, b):
                    return [
                        ratios(groups[task, tool, str(n), a, b])[0]
                        for n in range(center - 1, center + 2)
                    ]

                diff = changes("goose", "fast")
                saving = changes("tuned", "mask")
                ok = diff[1] >= 1.2 * max(diff[0], diff[2]) and saving[1] <= 0.90
                passed += int(ok)
                print(
                    task,
                    tool,
                    center,
                    int(ok),
                    *(
                        round((v - 1) * 100, 2)
                        for v in diff + saving + changes("goose", "mask")
                    ),
                )
                for n, x in zip(range(center - 1, center + 2), changes("fast", "fast")):
                    if abs(x - 1) > 0.05:
                        print("noise", task, tool, n, x)
    print("passed", passed, 8)


class Study(s.read_time.Reads):
    def replay(self, root):
        groups = super().replay(root)
        refs = {
            (r["case"], r["tool"], r["mode"]): r["obj"]
            for r in runtime.read(runtime.HERE / "spread/builds.csv")
        }
        for row in runtime.read(root / "builds.csv"):
            if row["mode"] != "mask":
                assert row["obj"] == refs[row["case"], row["tool"], row["mode"]]
        return groups


if __name__ == "__main__":
    study = Study({t: case(t) for t in s.INDIRECT}, SEED, 32, s.rk.DRIVER)
    runtime.cli(study, runtime.HERE / "near", report)
