"""Direct comparisons of the isolated guarded path with IR and native peers."""

from functools import partial
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ir01 import optimize
from projectpass import generate
import project_cases as extra
from trials.pick.programs import DRIVER
from versus_c.records import bench
from versus_c.records.controls import wide, measure, band
from versus_c.records.extent import match
from versus_c.pipeline.report import sizes

HERE = Path(__file__).resolve().parent
SEED = 201280
SIZES = {31: 65536, 1024: 4096, 8191: 512}
BASES = ("c", "wide", "ir")
PAIRS = (
    (("c", "c"),)
    + tuple((mode, "project") for mode in BASES)
    + tuple(("c", mode) for mode in bench.PEERS)
)
DRIVER_BYTES = DRIVER.read_bytes().replace(b"n > 32768", b"n > 65536")
assert DRIVER_BYTES != DRIVER.read_bytes()


class Kernel(bench.Kernel):
    def generate(self):
        if self.mode == "project":
            c, plans = generate(self.text)
            assert len(plans) == 1
        else:
            assert self.mode == "ir"
            c = optimize(self.text, compact=True)[0]
        bridge = extra.bridge if self.case in extra.COLUMNS else bench.bridge
        return c.build(True) + bridge(self.case)


def suite(cls=Kernel, seed=SEED, reps=24):
    cases = {}
    for case in (*bench.CALLS, "page192", *extra.COLUMNS):
        if case in extra.COLUMNS:
            key = case
            apps = {}
            for mode in ("c", "wide", *bench.PEERS):
                emit = extra.manual if mode in ("c", "wide", "cpp") else extra.peer
                apps[mode] = bench.Kernel(emit(case, mode), mode, case)
            text = (HERE / f"{case}.nova").read_text()
            samples = extra.samples(case, SIZES, seed)
            verify = partial(extra.verify, case)
        else:
            key = "page" if case == "page192" else case
            changed = case in ("page192", "partial")
            apps = bench.kernels(key, changed, {}, bench.PEERS)
            apps["wide"] = wide(key, changed)
            text = bench.source(key, changed)
            samples = bench.samples(key, changed, seed, SIZES)
            verify = partial(bench.verify, key, changed)
        for mode in ("ir", "project"):
            apps[mode] = cls(text, mode, key)
        cases[case] = bench.Case(apps, samples, PAIRS, verify)
    return bench.Study(cases, seed, reps, DRIVER_BYTES)


def results(study, root):
    groups = study.replay(root)
    for case in study.cases:
        for tool in ("gcc", "clang"):
            for n in SIZES:
                pairs = {(a, b): measure(groups, case, tool, n, a, b) for a, b in PAIRS}
                ratios = [x for a in BASES for x in pairs[a, "project"][0]]
                peak = max(pairs[a, "project"][2] for a in BASES)
                times, parts, _ = pairs["ir", "project"]
                passed = max(ratios) <= 1.1 and peak <= 32768
                gain = max(times) <= 0.8 and max(parts) < 1
                noisy = any(abs(x - 1) > 0.05 for x in pairs["c", "c"][0])
                yield (case, tool, n), pairs, passed, gain, noisy


def verdict(study, root, details):
    entries = list(results(study, root))
    for (case, tool, n), pairs, passed, gain, noisy in entries:
        print(
            case,
            tool,
            n,
            "pass",
            int(passed),
            "gain",
            int(gain),
            "noisy",
            int(noisy),
            *(a + " " + band(pairs[a, "project"][0]) for a in BASES),
        )
        if details:
            for (a, b), (values, parts, peak) in pairs.items():
                print("pair", case, tool, n, a, b, band(values), band(parts), peak)
    for n in SIZES:
        group = [r for r in entries if r[0][2] == n]
        print(
            "groups",
            n,
            len(group),
            "pass, gain, noisy",
            *(sum(r[k] for r in group) for k in (2, 3, 4)),
        )
    common = [
        case
        for case in study.cases
        if all(r[3] for r in entries if r[0][0] == case and r[0][2] == 8191)
    ]
    print("gain across chains", common)
    print("self", band([v for _, p, *_ in entries for v in p["c", "c"][0]]))
    sizes(root)


def main(study, root):
    if not __debug__:
        raise SystemExit("keep assertions")
    if "--verdict" in sys.argv:
        verdict(study, root, "--details" in sys.argv)
    elif "--match" in sys.argv:
        match(study, root)
    else:
        study.cli(root)


if __name__ == "__main__":
    os.environ["GOFLAGS"] = "-trimpath"
    main(suite(), HERE / "project")
