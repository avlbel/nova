"""Follow-up on glibc allocation policy. Never export allocator options to the shell."""

from argparse import ArgumentParser
import csv
from itertools import product
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
import tempfile

from series_cost import HERE, TAGS, documents, encoded, identities, native_time

LIMITS = ("default", "0", "131072", "33554432")
CASES = ("large", "reverse", "repeated")
ROLES = list(product(TAGS, CASES, LIMITS))
FIELDS = ["round", "tag", "case", "threshold", "ns", "rss_kib"]


def order():
    rng = Random(32103)
    for r in range(16):
        for role in rng.sample(ROLES, len(ROLES)):
            yield r, *role


def run(root, programs, dest):
    assert os.sched_getaffinity(0) == {0}
    assert not any(key.startswith("MALLOC_") or key == "GLIBC_TUNABLES" for key in os.environ)
    assert os.confstr("CS_GNU_LIBC_VERSION") == "glibc 2.41"
    meter = root / "meter"
    sp.run(["gcc", "-std=c11", "-O2", "driver_meter.c", "-o", meter], cwd=HERE, check=True)
    for tag, (_, digest) in identities().items():
        assert native_time.stamp((programs / tag).read_bytes())[1] == digest
    large = documents()["large"]
    paths = {}
    for key, items in zip(CASES, (large, large[::-1], [large[1]] * 16), strict=True):
        paths[key] = []
        for i, (raw, status) in enumerate(items):
            assert status == 0
            path = root / (key + str(i))
            path.write_bytes(raw)
            paths[key].append(path)

    def launch(tag, key, threshold):
        env = os.environ.copy()
        if threshold != "default":
            env["MALLOC_MMAP_THRESHOLD_"] = threshold
        cmd = [meter, root / "sample", programs / tag, *paths[key]]
        with (root / "out").open("wb") as out, (root / "err").open("wb") as err:
            sp.run(cmd, env=env, stdin=sp.DEVNULL, stdout=out, stderr=err, timeout=30, check=True)
        assert not (root / "err").read_bytes()
        assert (root / "out").read_bytes() == encoded(0, b"") * len(paths[key])
        return map(int, (root / "sample").read_text().split())

    for role in ROLES:
        ns, rss = launch(*role)
        assert ns > 0 and rss > 0
    with dest.open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(FIELDS)
        for key in order():
            writer.writerow((*key, *launch(*key[1:])))


def review(path):
    groups = {role: [] for role in ROLES}
    with path.open(newline="") as stream:
        reader = csv.reader(stream)
        assert next(reader) == FIELDS
        for line, (r, *role) in zip(reader, order(), strict=True):
            assert line[:4] == [str(r), *role]
            ns, rss = map(int, line[4:])
            assert ns > 0 and rss > 0
            groups[tuple(role)].append((ns, rss))
    print("tag case threshold median_us median_rss min_rss max_rss")
    peaks = {}
    for role, values in groups.items():
        assert len(values) == 16
        times, rss = zip(*values)
        peaks[role] = median(rss)
        print(*role, f"{median(times)/1000:.2f}", median(rss), min(rss), max(rss))
    print("large drop", all(peaks[t, "large", "131072"] <= .8 * peaks[t, "large", "default"]
                            for t in TAGS))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("data", type=Path)
    opt.add_argument("--run", type=Path, metavar="PROGRAMS")
    args = opt.parse_args()
    if args.run:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.run.resolve(), args.data)
    review(args.data)
