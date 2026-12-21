"""Two consecutive Nova calls with distinct inputs and an ordered result."""

from collections import Counter
from dataclasses import replace
from functools import cache, partial
import os
from pathlib import Path
from statistics import median
import subprocess as sp
import sys
import tempfile

from frame_calls import Control
from frames import (
    HERE,
    programs,
    label,
    keys,
    Study,
    Case,
    read,
    PEERS,
    observe,
    band,
    sizes,
)
from mixed import invoke, MAX
from versus_c.residue.kernels import disassembly

ROOT = HERE / "twins"
FORMS = (
    (1024, False, False),
    (1009, True, False),
    (1009, False, True),
    (1024, True, True),
)
LENGTHS = {**{n: 32768 for n in (3, 5, 7, 9, 17, 31)}, 1024: 2048, 500000: 7}
PAIRS = (
    ("c", "c"),
    ("fused", "fused"),
    ("fused", "split"),
    ("base", "split"),
    ("c", "fused"),
    ("c", "split"),
) + tuple(("c", k) for k in PEERS)
CALLER = """
fn combine(left: &Array<usize>, right: &Array<usize>) -> usize {
    let a = calibrate(left)
    let b = calibrate(right)
    return 2 * a + b
}
"""
BRIDGE = """
void batch(size_t n,size_t *restrict xs,size_t *restrict out) {
    Array_0_usize left={.data=xs,.len=n/2};
    Array_0_usize right={.data=xs+n/2,.len=n-n/2};
    out[0]=fn_combine(&left,&right);
}
"""


def caller(mode, text):
    # Reuse the checked-in single-input formulas, changing only the interface.
    if mode in ("c", "cpp"):
        start, loop = text.split("void batch")
        args, loop = loop.split("{", 1)
        return (
            start.replace('extern "C"\n', "")
            + """
static inline size_t score(size_t n, const size_t *xs) {"""
            + loop.replace("dst[0]=", "return ")
            + """
#ifdef __cplusplus
extern "C"
#endif
void batch"""
            + args
            + """{
    size_t mid=n/2;
    dst[0]=2*score(mid,xs)+score(n-mid,xs+mid);
}
"""
        )
    if mode == "rust":
        front, loop = text.split("    let mut ", 1)
        return (
            "fn score(events:&[usize])->usize {\n    let mut "
            + loop.split("*dst = ")[0]
            + loop.split("*dst = ")[1].replace(";\n}", "\n}")
            + "\n"
            + front
            + """    let (a,b) = events.split_at(n/2);
    *dst = 2*score(a)+score(b);
}
"""
        )
    if mode == "go":
        head, batch = text.split("//export batch")
        args, loop = batch.split("{", 1)
        loop = (
            loop.split("func main")[0]
            .replace("unsafe.Slice(xs, int(n))", "events")
            .replace("*dst = ", "return ")
        )
        return (
            head
            + "func score(events []C.size_t) C.size_t {"
            + loop
            + "//export batch"
            + args
            + """{
    events := unsafe.Slice(xs, int(n))
    mid := len(events)/2
    *dst = 2*score(events[:mid]) + score(events[mid:])
}

func main() {}
"""
        )
    assert mode == "goose"
    args, loop = text.split("{", 1)
    loop, rest = loop.split("    return xs.len;")
    loop = (
        loop.replace("i:i64 = 0", "i:i64 = start")
        .replace("i < xs.len", "i < end")
        .replace("dst[0] = ", "return ")
    )
    return (
        "fn score(xs: const u64[:], start:i64, end:i64) -> u64 {"
        + loop
        + "}\n"
        + args
        + """{
    let mid = xs.len / 2;
    dst[0] = 2 * score(xs,0,mid) + score(xs,mid,xs.len);
    return xs.len;"""
        + rest
    )


def apps(form):
    raw = programs(form)
    out = {m: replace(raw[m], text=caller(m, raw[m].text)) for m in ("c", *PEERS)}
    for m in ("base", "fused"):
        out[m] = replace(raw[m], text=raw[m].text + CALLER, bridge=BRIDGE)
    out["split"] = Control("split", out["fused"])
    return out


@cache
def facts(n, order, seed):
    state = seed
    data = []
    for i in range(n):
        state = (1664525 * state + 1013904223) % (1 << 32)
        data.append((MAX, 0, 1, MAX - 1)[i] if order == 3 and i < 4 else state)
    if order == 1:
        data.reverse()
    if order == 2:
        data.sort(key=lambda x: x % 251)
    checksum = sum(i * x for i, x in enumerate(data, 1)) & MAX
    scores = {}
    for d, affine, high in FORMS:

        def score(part):
            r = [x % d for x in part]
            scale, extra = (3, 7) if affine else (1, 0)
            peak = scale * max(r) + extra if high and r else 0
            return scale * sum(r) + extra * len(r) + sum(x >= 565 for x in r) + peak

        a = score(data[: n // 2])
        scores[d, affine, high] = a + a + score(data[n // 2 :])
    return [n, order, seed, checksum], scores


def sample(form, n, order, seed=71):
    args, scores = facts(n, order, seed)
    return args, [scores[form], MAX, MAX, MAX]


def verify(form, exe, k):
    for n in (
        0,
        1,
        2,
        3,
        7,
        10,
        13,
        14,
        15,
        17,
        31,
        32,
        33,
        63,
        64,
        65,
        257,
        1023,
        32768,
        999999,
        1000000,
    ):
        for order in range(4):
            args, expected = sample(form, n, order, 4294967295)
            assert invoke(exe, args, 2)[0] == expected, (form, k.mode, n, order)


def suite():
    cases = {}
    for form in FORMS:
        data = {
            f"{n}-{tag}": (*sample(form, n * 2, o), reps)
            for n, reps in LENGTHS.items()
            for o, tag in enumerate(keys.ORDERS)
        }
        cases[label(*form)] = Case(apps(form), data, PAIRS, partial(verify, form))
    return Study(cases, 201268, 24, keys.DRIVER)


def validate(study):
    study.replay(ROOT)
    with tempfile.TemporaryDirectory() as work:
        paths, builds = study.prepare(Path(work))
        for r, new in zip(read(ROOT / "builds.csv"), builds, strict=True):
            k = r["case"], r["tool"], r["mode"]
            assert all(
                r[i] == new[i]
                for i in (
                    "case",
                    "tool",
                    "mode",
                    "source",
                    "payload",
                    "binary",
                    "assembly",
                )
            ), k
            if k[-1] not in ("fused", "split"):
                continue
            exe = paths[k]
            batch = disassembly(exe, "batch")
            combine = disassembly(exe, "fn_combine")
            assert " T fn_combine\n" in sp.check_output(["nm", "-g", exe], text=True)
            print(
                *k,
                "via_combine",
                "<fn_combine>" in batch,
                "calls",
                combine.count("<fn_calibrate>"),
                "fallback_refs",
                combine.count("<nova_slow_calibrate>"),
            )
        print("identical", len(builds))


def report(study):
    groups = study.replay(ROOT)
    sizes(ROOT)
    print(
        "pairs",
        sum(map(len, groups.values())),
        "peak KiB",
        max(max(r[3:]) for g in groups.values() for r in g),
    )
    controls = []
    for n, reps in LENGTHS.items():
        counts = Counter()
        for case in study.cases:
            for tool in ("gcc", "clang"):
                stats = {}
                times = {}
                for a, b in PAIRS:
                    q, sub, peak = stats[a, b] = observe(groups, case, tool, n, a, b)
                    if a == b:
                        controls.extend(q)
                        if min(q) < 0.90 or max(q) > 1.10:
                            print("noise", case, tool, n, a, band(q))
                    if a == "c":
                        g = groups[case, tool, f"{n}-original", a, b]
                        times[b] = round(median(r[1] for r in g) / reps, 2)
                    if "--details" in sys.argv:
                        print("pair", case, tool, n, a, b, band(q), band(sub), peak)
                q, sub, _ = stats["fused", "split"]
                gain = max(q) <= 0.9 and max(sub) < 1
                reg = max(q) > 1.1
                passed = all(
                    max(stats[a, "split"][0]) <= 1.1 and stats[a, "split"][2] <= 32768
                    for a in ("c", "base")
                )
                counts["gain"] += gain
                counts["reg"] += reg
                counts["pass"] += passed
                print(
                    "trial",
                    case,
                    tool,
                    n,
                    gain,
                    reg,
                    passed,
                    band(q),
                    band(stats["c", "split"][0]),
                    band(stats["base", "split"][0]),
                )
                print("ns", case, tool, n, times)
        print("totals", n, counts["gain"], counts["reg"], counts["pass"])
    print("self", band(controls))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    os.environ["GOFLAGS"] = "-trimpath"
    study = suite()
    if "--verdict" in sys.argv:
        report(study)
    elif "--match" in sys.argv:
        validate(study)
    elif "--machine" in sys.argv:
        from reduce_machine import inspect

        inspect(study, ROOT)
    else:
        study.cli(ROOT)
