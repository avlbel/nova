"""Two non-table counts and a one-reduction manual control."""

from functools import cache
import os
import sys
from statistics import median

from counts import Count, SIZES, Case, Study, HERE, match, ratios, band, sizes
from keys import Kernel, invoke, MAX, SIZES as REPS
from test_ircount01 import TALLY

BRIDGE = """
void batch(size_t n,int32_t *restrict xs,size_t *restrict dst) {
    Array_0_i32 v={.data=xs,.len=n};
    dst[0]=fn_tally(&v,0);
}
"""
TAGS = ("original", "reverse", "sorted")
PEERS = ("cpp", "goose", "rust", "go")


@cache
def sample(n, order, seed=61):
    state = seed
    data = []
    for _ in range(n):
        state = (1664525 * state + 1013904223) % (1 << 32)
        data.append(state % 251 - 125)
    if order == 1:
        data.reverse()
    if order == 2:
        data.sort()
    if order == 3:
        data[: min(3, n)] = [-2147483648, 0, 2147483647][:n]
    checksum = sum(i * (x & 0xFFFFFFFF) for i, x in enumerate(data, 1)) & MAX
    answer = sum(x < 0 for x in data) + sum(x < 0 for x in data[2:])
    return [n, order, seed, checksum], [answer, MAX, MAX, MAX]


def verify(exe, k):
    for n in (0, 1, 2, 3, 7, 8, 9, 31, 32, 33, 251, 1024, 8191, 1000000):
        for order in range(4):
            args, expected = sample(n, order, 4294967295)
            assert invoke(exe, args, 2)[0] == expected, (k.mode, n, order)


def suite():
    apps = {
        k: Count(TALLY, k, BRIDGE)
        for k in ("base", "both", "stream", "both_count", "stream_count")
    }
    for mode in ("c", "correction", "cpp"):
        prefix = "#define CORRECTION\n" if mode == "correction" else ""
        apps[mode] = Kernel(prefix + (HERE / "tally.c").read_text(), mode)
    for k, ext in (("go", "go"), ("rust", "rs"), ("goose", "goose")):
        apps[k] = Kernel((HERE / ("tally." + ext)).read_text(), k)
    samples = {
        f"{n}-{tag}": (*sample(n, i), REPS[n])
        for n in SIZES
        for i, tag in enumerate(TAGS)
    }
    pairs = (
        ("c", "c"),
        ("stream_count", "stream_count"),
        ("both", "both_count"),
        ("both", "stream"),
    )
    pairs += tuple(
        (a, "stream_count") for a in ("base", "stream", "both_count", "c", "correction")
    )
    pairs += tuple(("c", k) for k in (*PEERS, "correction"))
    return Study(
        {"tally": Case(apps, samples, pairs, verify)},
        201254,
        24,
        (HERE / "tally_driver.c").read_bytes(),
    )


def report(study, root):
    sizes(root)
    groups = study.replay(root)
    controls = []
    print(
        "pairs",
        sum(map(len, groups.values())),
        "peak KiB",
        max(max(r[3:]) for g in groups.values() for r in g),
    )
    for tool in ("gcc", "clang"):
        for n in SIZES:
            failed = []
            us = {}
            for a, b in study.cases["tally"].pairs:
                entries = [groups["tally", tool, f"{n}-{tag}", a, b] for tag in TAGS]
                q = [ratios(g) for g in entries]
                values = [v[0] for v in q]
                if a == b:
                    controls.extend(values)
                if a in ("base", "c", "correction") and b == "stream_count":
                    if (
                        max(values) > 1.1
                        or max(row[4] for g in entries for row in g) > 32768
                    ):
                        failed.append(a)
                if a == "stream" and b == "stream_count":
                    proved = q[0][0] <= 0.8 and max(q[0][1:]) < 1
                if a == "c":
                    us[b] = round(median(r[1] for r in entries[0]) / REPS[n] / 1000, 4)
                print(
                    "pair",
                    tool,
                    n,
                    a,
                    b,
                    *(round((r - 1) * 100, 2) for r in values),
                    band(q[0][1:]),
                )
            print("full", tool, n, failed or "OK", "gain", proved, "us", us)
    print("controls", band(controls))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    os.environ["GOFLAGS"] = "-trimpath"
    root = HERE / "tally"
    if "--verdict" in sys.argv:
        report(suite(), root)
    elif "--match" in sys.argv:
        match(suite(), root)
    else:
        suite().cli(root)
