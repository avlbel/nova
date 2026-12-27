"""Haswell and no-vector controls, separately scheduled after the first study."""

import argparse
import json
from statistics import median
import subprocess as sp
import sys

from study import DRIVER, HERE, Kernel, Pilot, TASKS, build, cli, compile_app, digest, ratios, workload
from fields import Fixed

OPTIONS = ["-O3", "-march=haswell", "-fPIE"]
SCALAR = {"gcc": ["-fno-tree-vectorize"], "clang": ["-fno-vectorize", "-fno-slp-vectorize"]}
PAIRS = (("c", "c"), ("c", "blood"), ("c", "nova"), ("c", "both"),
         ("c", "scalar"), ("scalar", "blood"))
TAIL = (HERE / "tail.c").read_bytes()


def controls(task):
    sample = workload(task)
    sample.kernels = {k: sample.kernels[k] for k in ("c", "nova", "blood")}
    sample.kernels.update(both=Fixed(task, "both"), scalar=Kernel(sample.kernels["c"].text, "scalar"))
    sample.pairs = PAIRS
    return sample


def compile_control(folder, tool, kernel, sanitize, host):
    if kernel.mode == "blood":
        return compile_app(folder, tool, kernel, sanitize, host)
    if kernel.mode in ("nova", "both"):
        host = b"#define NOVA\n" + host
    flags = OPTIONS + (SCALAR[tool] if kernel.mode == "scalar" else [])
    return build(folder, tool, kernel, sanitize, host, object_flags=flags)


class Tuned(Pilot):
    options = OPTIONS
    builder = staticmethod(compile_control)

    def prepare(self, tmp, sanitize=False, inspect=False):
        result = super().prepare(tmp, sanitize, inspect)
        if not sanitize:
            folder = tmp / "charges"
            (folder / "tail.c").write_bytes(TAIL)
            sp.run(["gcc", "-O2", "-std=c11", "tail.c", "libcharges.a",
                    "-lm", "-ldl", "-pthread", "-o", "tail"], check=True, cwd=folder)
            sp.run(["./tail"], check=True, cwd=folder, timeout=30)
        return result

    def metadata(self, cpu):
        env = super().metadata(cpu)
        env.update(scalar=SCALAR, tail=digest(TAIL))
        return env

    def replay(self, root):
        env = json.loads((root / "env.json").read_text())
        assert env["scalar"] == SCALAR and env["tail"] == digest(TAIL)
        return super().replay(root)


def report(groups):
    print("pairs", sum(map(len, groups.values())))
    for task in TASKS:
        for tool in SCALAR:
            for a, b in PAIRS:
                rows = [g for (t, cc, _, x, y), g in groups.items()
                        if (t, cc, x, y) == (task, tool, a, b)]
                values = [ratios(g)[0] for g in rows]
                peak = max(row[4] for g in rows for row in g)
                print(task, tool, a, b, f"{min(values):.4f} {median(values):.4f} {max(values):.4f}", peak)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--second", action="store_true")
    opts, sys.argv[1:] = parser.parse_known_args()
    study = Tuned({t: controls(t) for t in TASKS}, 201671 + opts.second, 24, DRIVER)
    cli(study, HERE / ("tuned2" if opts.second else "tuned1"), report)
