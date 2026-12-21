"""Paired exposure of loop bounds, source pointers and inlining."""

from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

import project
from project import HERE, bench, extra, SIZES, band, measure
from capturepass import generate, VARIANTS
from versus_c.residue.kernels import FLAGS, build, disassembly

SEED = 201282
BASES = ("c", "wide", "ir", "project")
CONTROLS = ("shelf", "page192")
OTHER = ("length", "inputs", "force", "inline")
MAIN = (("c", "c"),) + tuple((k, "capture") for k in BASES)
EXTRA = tuple(("project", k) for k in OTHER) + (("capture", "inline"),)


class Kernel(project.Kernel):
    def generate(self):
        if self.mode == "ir":
            return super().generate()
        c, plans = generate(self.text, self.mode)
        assert len(plans) == 1
        bridge = extra.bridge if self.case in extra.COLUMNS else bench.bridge
        return c.build(True) + bridge(self.case)


def suite():
    study = project.suite()
    study.seed = SEED
    for name, case in study.cases.items():
        apps = case.kernels
        src = apps["project"]
        case.kernels = {k: apps[k] for k in BASES}
        for mode in ("capture", *OTHER) if name in CONTROLS else ("capture",):
            case.kernels[mode] = Kernel(src.text, mode, src.case)
        case.pairs = MAIN + (EXTRA if name in CONTROLS else ())
    return study


def machine(study):
    with tempfile.TemporaryDirectory() as work:
        driver = Path(work) / "driver.c"
        driver.write_bytes(study.driver_bytes)
        for name, case in study.cases.items():
            src = case.kernels["project"]
            for mode in VARIANTS:
                kernel = Kernel(src.text, mode, src.case)
                code = kernel.generate()
                if mode == "project":
                    assert code == src.generate()
                line = next(
                    i
                    for i, s in enumerate(code.splitlines(), 1)
                    if s.startswith("for (size_t nova_i=0;")
                )
                for tool in ("clang", "gcc"):
                    folder = Path(work) / (name + "_" + mode + "_" + tool)
                    build(folder, tool, kernel, driver=driver)
                    case.verify(folder / "app", kernel)
                    # Inspect the same TU with optimization remarks enabled.
                    flags = (
                        ["-Rpass=loop-vectorize", "-Rpass-analysis=loop-vectorize"]
                        if tool == "clang"
                        else ["-fopt-info-vec-optimized"]
                    )
                    p = sp.run(
                        [
                            tool,
                            *FLAGS,
                            *flags,
                            "-std=c11",
                            "-c",
                            "work.c",
                            "-o",
                            "remarks.o",
                        ],
                        cwd=folder,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                    assert (folder / "work.o").read_bytes() == (
                        folder / "remarks.o"
                    ).read_bytes()
                    messages = [
                        r
                        for r in p.stderr.splitlines()
                        if r.startswith(f"work.c:{line}:")
                    ]
                    vectors = any(
                        "vectorized loop" in s or "loop vectorized" in s
                        for s in messages
                    )
                    count = any(
                        "could not determine number of loop iterations" in s
                        for s in messages
                    )
                    batch = disassembly(folder / "app", "batch")
                    call = bool(re.search(r"(?:call|jmp)\s+\w+ <fn_", batch))
                    print(
                        name,
                        tool,
                        mode,
                        int(vectors),
                        int(count),
                        int(call),
                        flush=True,
                    )


def verdict(study, root, details):
    groups = study.replay(root)
    assert (root / "inputs.csv").read_bytes() == (
        HERE / "project/inputs.csv"
    ).read_bytes()
    for n in SIZES:
        both = []
        for tool in ("gcc", "clang"):
            ok = win = noisy = 0
            good = set()
            for name, case in study.cases.items():
                scores = {
                    (a, b): measure(groups, name, tool, n, a, b) for a, b in case.pairs
                }

                def gain(a, b):
                    ratios, splits, _ = scores[a, b]
                    return max(ratios) <= 0.8 and max(splits) < 1

                paid = all(
                    max(scores[a, "capture"][0]) <= 1.1
                    and scores[a, "capture"][2] <= 32768
                    for a in project.BASES
                )
                noise = any(abs(x - 1) > 0.05 for x in scores["c", "c"][0])
                if gain("ir", "capture"):
                    good.add(name)
                ok += paid
                win += gain("project", "capture")
                noisy += noise
                print(
                    name,
                    tool,
                    n,
                    int(paid),
                    int(noise),
                    int(gain("ir", "capture")),
                    int(gain("project", "capture")),
                    *(band(scores[k, "capture"][0]) for k in BASES),
                )
                if details:
                    for (a, b), (values, parts, peak) in scores.items():
                        print(
                            "pair",
                            name,
                            tool,
                            n,
                            a,
                            b,
                            band(values),
                            band(parts),
                            peak,
                            int(gain(a, b)),
                        )
            both.append(good)
            print(
                "groups",
                n,
                tool,
                "pass, IR gain, Project gain, noisy",
                ok,
                len(good),
                win,
                noisy,
            )
        print("common", n, sorted(both[0] & both[1]))
    project.sizes(root)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    root = HERE / "capture"
    if "--machine" in sys.argv:
        machine(suite())
    elif "--verdict" in sys.argv:
        verdict(suite(), root, "--details" in sys.argv)
    else:
        project.main(suite(), root)
