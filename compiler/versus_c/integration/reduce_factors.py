"""Cross the two independent loop checks with packing and forwarding."""

from dataclasses import dataclass
from functools import partial
import os
from statistics import median
import sys

import keys
from counts import Count, match, ratios, read, band, sizes
from mixed import HERE, Case, Study, Kernel
from reduction import lower


@dataclass(frozen=True)
class Probe:
    mode: str
    stream: bool = False
    reserve: bool = False
    bounded: bool = True
    pack: bool = True
    text: str = keys.SIMPLE

    def generate(self):
        code, sites, pre = lower(
            self.text,
            pack=self.pack,
            stream=self.stream,
            reserve=self.reserve,
            bounded=self.bounded,
        )
        assert sites == ([("summary", "16:16", 250)] if self.bounded else [])
        assert pre == (["summary"] if self.reserve else [])
        return code + keys.BRIDGE


@dataclass(frozen=True)
class Scalar:
    mode: str
    kernel: object
    no_vectorize: bool = True

    @property
    def text(self):
        return self.kernel.text

    def generate(self):
        return self.kernel.generate()


def programs():
    ref = keys.kernels(True)
    apps = {
        name: ref[name] for name in ("base", "c", "two", "cpp", "rust", "go", "goose")
    }
    for mode in ("both_count", "stream_count"):
        apps[mode] = Count(keys.SIMPLE, mode)
    apps.update(
        sum=Probe("sum"),
        pre=Probe("pre", reserve=True, bounded=False),
        joint=Probe("joint", reserve=True),
        fused=Probe("fused", stream=True),
    )
    for mode in ("sum", "pre", "joint", "fused"):
        k = apps[mode]
        apps[mode + "_wide"] = Probe(
            mode + "_wide", k.stream, k.reserve, k.bounded, False
        )
    for name in ("static8", "static64", "c_check"):
        text = apps["two"].text
        if name == "c_check":
            text = "#include <stdlib.h>\n" + text.replace(
                "hash+=k;", "if(hash>SIZE_MAX-k) abort();\n        hash+=k;"
            )
        else:
            t = "uint8_t" if name == "static8" else "size_t"
            text = text.replace("uint8_t keys", "static " + t + " keys")
        assert text != apps["two"].text
        apps[name] = Kernel(text, name)
    for name in ("c", "two", "joint", "fused"):
        mode = name + "_scalar"
        apps[mode] = Scalar(mode, apps[name])
    return apps


PAIRS = (
    ("c", "c"),
    ("two", "two"),
    ("joint", "joint"),
    ("fused", "fused"),
    ("c", "two"),
    ("c_scalar", "two_scalar"),
    ("c", "c_scalar"),
    ("two", "two_scalar"),
    ("two", "c_check"),
    ("two", "static8"),
    ("static8", "static64"),
    ("both_count", "stream_count"),
    ("both_count", "sum"),
    ("both_count", "pre"),
    ("pre", "joint"),
    ("sum", "joint"),
    ("both_count", "joint"),
    ("stream_count", "fused"),
    ("stream_count", "joint"),
    ("joint", "fused"),
    ("sum_wide", "sum"),
    ("pre_wide", "pre"),
    ("joint_wide", "joint"),
    ("fused_wide", "fused"),
    ("joint_wide", "fused_wide"),
    ("joint", "joint_scalar"),
    ("fused", "fused_scalar"),
    ("joint_scalar", "fused_scalar"),
    ("two", "stream_count"),
    ("two", "both_count"),
    ("two", "sum"),
    ("two", "pre"),
    ("two", "joint"),
    ("two", "fused"),
    ("base", "joint"),
    ("base", "fused"),
    ("c", "joint"),
    ("c", "fused"),
    ("c", "cpp"),
    ("c", "rust"),
    ("c", "go"),
    ("c", "goose"),
)


def suite():
    samples = {
        f"{n}-{tag}": (*keys.batch(n, order, 1), reps)
        for n, reps in keys.SIZES.items()
        for order, tag in enumerate(keys.ORDERS)
    }
    case = Case(programs(), samples, PAIRS, partial(keys.check, 1))
    return Study({"simple": case}, 201255, 48, keys.DRIVER)


def verdict(
    study, root, primary=("joint", "fused"), gates=("base", "stream_count", "c", "two")
):
    sizes(root)
    groups = study.replay(root)
    peak = max(max(r[3:]) for g in groups.values() for r in g)
    print("pairs", sum(map(len, groups.values())), "peak KiB", peak)
    controls = []
    for case, data in study.cases.items():
        for tool in ("gcc", "clang"):
            for n in keys.SIZES:
                stats = {}
                times = {}
                for a, b in data.pairs:
                    entries = [
                        groups[case, tool, f"{n}-{tag}", a, b] for tag in keys.ORDERS
                    ]
                    q = [ratios(g) for g in entries]
                    values = [r[0] for r in q]
                    stats[a, b] = (max(values), max(r[4] for g in entries for r in g))
                    if a == b:
                        controls.extend(values)
                    if a == "c":
                        times[b] = round(
                            median(r[1] for r in entries[0]) / keys.SIZES[n] / 1000, 4
                        )
                    if "--details" in sys.argv:
                        print(
                            "pair",
                            case,
                            tool,
                            n,
                            a,
                            b,
                            *(round((r - 1) * 100, 2) for r in values),
                            band(q[0][1:]),
                            "gain" if values[0] <= 0.90 and max(q[0][1:]) < 1 else "-",
                            "slow" if values[0] >= 1.1 and min(q[0][1:]) > 1 else "-",
                        )
                for b in primary:
                    failed = [
                        a
                        for a in gates
                        if stats[a, b][0] > 1.10 or stats[a, b][1] > 32768
                    ]
                    print("full", case, tool, n, b, failed or "OK")
                print("us", case, tool, n, times)
    print("controls", band(controls))


def same(study, root):
    old = HERE / "counts"
    prior = {(r["case"], r["tool"], r["mode"]): r for r in read(old / "builds.csv")}
    same = 0
    for row in read(root / "builds.csv"):
        key = row["case"], row["tool"], row["mode"]
        if key in prior:
            assert all(
                row[k] == prior[key][k] for k in ("payload", "binary", "assembly")
            ), key
            same += 1
    print("matched #110", same)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    os.environ["GOFLAGS"] = "-trimpath"
    folder = HERE / "reduce_factors"
    if "--verdict" in sys.argv:
        verdict(suite(), folder)
        same(suite(), folder)
    elif "--match" in sys.argv:
        match(suite(), folder)
    else:
        suite().cli(folder)
