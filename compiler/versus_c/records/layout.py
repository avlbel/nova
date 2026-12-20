"""Independent input offsets and output strides within the same executable."""

from array import array
from functools import partial
import os
from pathlib import Path
from statistics import median
import subprocess as sp
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from nova01 import Compiler
from versus_c.records.bench import PEERS, Kernel, source
from versus_c.records.extent import (
    Case,
    Study,
    HERE,
    Dynamic,
    invoke,
    hand,
    verify,
    samples,
    batch,
    TAGS,
    match,
    measure,
    band,
)
from versus_c.records.small import foreign
from versus_c.records.factors import Three, Shared, Direct, Forward
from versus_c.pipeline.report import sizes

DRIVER = HERE / "layout_driver.c"
SEED = 201260
SIZES = {1024: 6144}
POINTS = ("00", "10", "80", "01", "08", "88")
ORDER = (
    ("c", "c"),
    ("c", "three"),
    ("three", "shared"),
    ("shared", "direct"),
    ("c", "direct"),
    ("wide", "direct"),
    ("base", "direct"),
    ("direct", "forward"),
)
SHIFT = ("c", "three", "shared", "direct")
PAIRS = (
    tuple((a + p, b + p) for p in POINTS for a, b in ORDER)
    + tuple((k + "00", k + p) for p in POINTS[1:] for k in SHIFT)
    + tuple(("c" + p, k + p) for p in ("00", "88") for k in PEERS)
)
MODES = dict(base=Compiler, three=Three, shared=Shared, direct=Direct, forward=Forward)


def adapt(mode, code):
    if mode == "rust":
        code = code.replace("p:*mut usize)", "p:*mut usize, stride:usize)")
        code = code.replace(
            "from_raw_parts_mut(p,len)", "from_raw_parts_mut(p,2*stride+n)"
        )
    elif mode == "go":
        code = code.replace("p *C.size_t)", "p *C.size_t, step C.size_t)")
        code = code.replace(
            "dst := unsafe.Slice(p, int(length))",
            "stride := int(step)\n    dst := unsafe.Slice(p, 2*stride+n)",
        )
    elif mode == "goose":
        code = code.replace(
            "let n = src.len / 3;",
            "let n = src.len / 3;\n    let stride = (dst.len - n) / 2;",
        )
    else:
        assert code.count("restrict out) {") == 1
        code = code.replace("restrict out) {", "restrict out, size_t stride) {")
    if mode in MODES:
        assert code.count("*n,.len=n") >= 2
        for j in (1, 2):
            col = f".data=out+{j}*n,"
            assert code.count(col) == 1
            code = code.replace(col, f".data=out+{j}*stride,")
    else:
        dst = "dst" if mode in ("rust", "go", "goose") else "out"
        for factor in ("", "1*", "2*"):
            code = code.replace(f"{dst}[{factor}n+i]", f"{dst}[{factor}stride+i]")
        assert code.count("stride+i]") == 4
    return code


class Spaced(Dynamic):
    def generate(self):
        return adapt(self.mode, super().generate())


def kernels(changed):
    raw = {k: hand(changed, k == "wide") for k in ("c", "wide")}
    raw.update({k: foreign(changed, k) for k in PEERS})
    apps = {k: Kernel(adapt(k, text), k, "page") for k, text in raw.items()}
    for k, cls in MODES.items():
        apps[k] = Spaced(source("page", changed), k, "page", cls)
    return apps


def alias(exe, point):
    if point == "00":
        return exe
    path = exe.with_name(f"app_{point[0]}_{point[1]}")
    path.symlink_to(exe.name)
    return path


def check_position(path, point, xs, ys):
    probe = sp.run(
        [path, str(len(xs)), "2"],
        input=array("Q", xs).tobytes(),
        capture_output=True,
        check=True,
        timeout=30,
        cwd=path.parent,
        env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0", NOVA_LAYOUT_PROBE="1"),
    )
    addresses, data = probe.stdout.split(b"\n", 1)
    i, g = map(int, point)
    pitch = 8 * (len(xs) // 3 + g)
    assert list(map(int, addresses.split())) == [
        8 * i,
        0,
        pitch % 4096,
        2 * pitch % 4096,
    ]
    assert data == array("Q", ys).tobytes()


class Layout(Study):
    def prepare(self, tmp, sanitize=False, inspect=False):
        paths, builds = super().prepare(tmp, sanitize, inspect)
        checks = 0
        for (name, tool, mode), exe in list(paths.items()):
            case = self.cases[name]
            changed = name == "page_edit"
            for point in POINTS:
                path = alias(exe, point)
                assert path.samefile(exe)
                paths[name, tool, mode + point] = path
                for xs, ys, _ in case.samples.values():
                    check_position(path, point, xs, ys)
                    checks += 1
                for n, k in ((0, 0), (1, 0), (1, 1), (17, 1), (17, 16), (10922, 5461)):
                    xs, ys = batch([(2**64 - 1, 257, 2**64 - 1)] * n, k, changed)
                    assert invoke(path, xs, 2)[0] == ys
        print("position probes", checks, flush=True)
        return paths, builds


def suite():
    cases = {}
    for changed, name in enumerate(("page", "page_edit")):
        data = samples(changed, SIZES, SEED, sizes=SIZES)
        cases[name] = Case(kernels(changed), data, PAIRS, partial(verify, changed))
    return Layout(cases, SEED, 32, DRIVER.read_bytes())


def direction(values):
    q, sub, _ = values
    if min(q) >= 1.10 and min(sub) > 1:
        return "slower"
    if max(q) <= 0.90 and max(sub) < 1:
        return "faster"
    return "-"


def report(study, root):
    groups = study.replay(root)
    print(
        "pairs",
        sum(map(len, groups.values())),
        "peak KiB",
        max(max(row[3:]) for g in groups.values() for row in g),
    )
    sizes(root)
    counts = dict.fromkeys(POINTS, 0)
    controls = []
    for case, config in study.cases.items():
        for tool in ("gcc", "clang"):
            for tag in TAGS:
                name = (case, tool, f"1024-{tag}")
                values = {(a, b): measure(groups, *name, a, b) for a, b in config.pairs}
                if "--details" in sys.argv:
                    for (a, b), result in values.items():
                        q, sub, peak = result
                        print(
                            "pair",
                            *name,
                            a,
                            b,
                            band(q),
                            band(sub),
                            peak,
                            direction(result),
                        )
                initial = direction(values["shared00", "direct00"])
                for p in POINTS:
                    c = values["c" + p, "c" + p][0]
                    controls.extend(c)
                    failed = []
                    for base in ("c", "wide", "base"):
                        q, _, peak = values[base + p, "direct" + p]
                        if max(q) > 1.10 or peak > 32768:
                            failed.append(base)
                    counts[p] += not failed
                    effect = values["shared" + p, "direct" + p]
                    shifts = []
                    explains = False
                    if p != "00":
                        for k in SHIFT:
                            movement = values[k + "00", k + p]
                            mark = direction(movement)
                            shifts.append(f"{k} {band(movement[0])} {mark}")
                            if k in ("shared", "direct") and mark != "-":
                                explains |= (
                                    initial == "slower" and max(effect[0]) < 1.10
                                )
                    noisy = min(c) < 0.90 or max(c) > 1.10
                    print(
                        "result",
                        *name,
                        p,
                        ",".join(failed) or "OK",
                        "noise" if noisy else "clean",
                        band(effect[0]),
                        direction(effect),
                        "explains" if explains else "-",
                        *shifts,
                    )
                    if p in ("00", "88"):
                        order = name[2] + "-shuffle"
                        us = {}
                        for k in ("c", *PEERS, "three", "direct"):
                            rows = groups[case, tool, order, "c" + p, k + p]
                            us[k] = round(
                                median(r[1] for r in rows)
                                / config.samples[order][2]
                                / 1000,
                                4,
                            )
                        print("us", *name, p, us)
    print("passed", counts, sum(counts.values()))
    print("self", band(controls))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    os.environ["GOFLAGS"] = "-trimpath"
    root = HERE / "layout"
    if "--verdict" in sys.argv:
        report(suite(), root)
    elif "--match" in sys.argv:
        match(suite(), root)
    else:
        suite().cli(root)
