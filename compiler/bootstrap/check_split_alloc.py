"""Check explicit check/check-series requests independently of RSS and timing."""
from argparse import ArgumentParser, Namespace
import csv
from hashlib import sha256
from io import StringIO
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess as sp
from tempfile import TemporaryDirectory, TemporaryFile
from typing import NamedTuple

from check_split import HERE, TAGS, verify_kit
from split_alloc import cases
from unify_alloc import FLAG, build, inputs, invoke, point, validate


class Sample(NamedTuple):
    tokens: int
    nodes: int
    heads: int
    graph: int
    calls: int
    total: int
    peak: int
    sizes: list[int]  # negative for mmap


ZERO = Sample(0, 0, 0, 0, 0, 0, 0, [])
ARGUMENTS = (2, b"", b'{"code":"B4_INPUT","reason":"arguments","pos":null,"span":null}\n')


def instrument(d, src, cc, split):
    """Make two observations in a private copy, retaining the real entry points."""
    d.mkdir()
    shutil.copyfile(HERE / "check_split_alloc.c", d / "check_split_alloc.c")
    driver = (src / "native_check_driver.c").read_text()
    phase = "begin" if split else "steps"
    start = f"S_Step step = fn_profile_{phase}("
    assert driver.count(start) == 1
    end = driver.index(";", driver.index(start)) + 1
    observe = "\n    tables(tokens.len, nodes.len, heads.len, !step.f_status);"
    (d / "native_check_driver.c").write_text(driver[:end] + observe + driver[end:])
    series = (src / "series_check.c").read_text()
    call = "int status = check_path(argv[i]);"
    assert series.count(call) == 1
    (d / "series_check.c").write_text(series.replace(call, call + "\n        module_done();"))
    flags = ["-DSPLIT_CHECK"] if split else []
    for app, extra in (("check", []), ("check-series", ["-DB4_LOCAL_SCRATCH", "-DB4_BRIEF"])):
        sp.run([cc, "-std=c11", "-O2", "-pedantic-errors", *flags, *extra, "-I", src,
                "check_split_alloc.c", "-o", app], cwd=d, check=True, timeout=180)
    for probe in ("boundary", "overflow", "map", "unmap"):
        p = sp.run([d / "check-series"], env={"PROBE": probe}, capture_output=True, timeout=10)
        expected = 0 if probe == "boundary" else -signal.SIGABRT
        assert not p.stdout and p.returncode == expected, (src, probe, p.stderr[:240])
        if probe == "overflow":
            assert b"count <= SIZE_MAX / width" in p.stderr
        elif probe == "map":
            assert b"stack reservation failed" in p.stderr
        else:
            assert not p.stderr


def measure(app, expected, *args, **stdin):
    with TemporaryFile() as log:
        fd = log.fileno()
        p = sp.run([app, *args], **stdin, pass_fds=(fd,), env={"ALLOC_FD": str(fd)},
                   capture_output=True, timeout=30)
        assert (p.returncode, p.stdout, p.stderr) == expected, (app, args, p.stderr[:240])
        log.seek(0)
        *lines, high = log.read().splitlines()
    rows = []
    for line in lines:
        t, n, h, graph, calls, total, peak, *sizes = map(int, line.split())
        assert calls == len(sizes) and sum(map(abs, sizes)) == total
        for size in sizes:
            assert size and (size < 0) == (app.name == "check-series" and abs(size) >= 16384)
        rows.append(Sample(t, n, h, graph, calls, total, peak, sizes))
    assert int(high) == max((row.peak for row in rows), default=0)
    return rows


def compare(name, length, reference, a, b):
    tokens, high, sizes = reference
    assert a.tokens == b.tokens == tokens
    if name in ("oversize", "utf8"):
        assert a == b == ZERO and not sizes and not high
        return
    assert 2 <= tokens <= length + 2 and high == sum(sizes) and len(sizes) in (16, 19)
    t, n, h, p = b[:4]
    assert a[:4] == (t, n, h, 1) and p == (len(sizes) == 19), (name, a, b)
    # Discard only the two buffers for C output in the independent emit.
    assert list(map(abs, b.sizes)) == sizes[:14] + sizes[16:]
    assert list(map(abs, a.sizes)) == sizes[:12] + [k*t for k in (40, 8, 32, 32, 48)]
    front = 40*(length+2) + 288*t
    result = 48*max(1, n) + 32*max(1, h)
    graph = 40*max(1, h) + 8*t + 16*max(1, 2*h)
    assert sum(sizes[:12]) == front and sum(sizes[12:14]) == result
    assert sum(sizes[16:]) == p*graph
    assert a.calls == 17 and a.total == a.peak == front + 160*t
    assert b.calls == 14 + 3*p and b.total == front + result + p*graph
    assert b.peak == max(front, front - 64*t + result + p*graph)
    assert b.total <= a.total and b.peak <= a.peak, (name, a, b)
    if name == "dense_error":
        assert (t, n, h, p) == (131074, 0, 0, 0)
        assert (a.peak, b.peak) == (63964112, 42992272) and 10*b.peak <= 7*a.peak
    if name in ("cycle", "hidden_cycle"):
        assert p == 1
    if name == "late":
        assert n and h and not p


def stats(rows):
    sizes = [size for row in rows for size in row.sizes]
    arrays = [size for size in sizes if size > 0]
    maps = [-size for size in sizes if size < 0]
    return (len(sizes), sum(row.total for row in rows), max(row.peak for row in rows),
            len(arrays), sum(arrays), len(maps), sum(maps))


def audit(root, sources, kit, tag, docs):
    root.mkdir()
    profile, cc = tag.split("-")
    verify_kit(kit)
    emit = build(root / "emit", Namespace(kit=kit, profile=profile, cc=cc), docs, False)
    hosts = [root / v for v in "ab"]
    for d in hosts:
        instrument(d, sources / d.name, cc, d.name == "b")
        assert measure(d / "check", ARGUMENTS, "extra", input=b"") == [ZERO]
        fd = os.open(root, os.O_RDONLY)
        try:
            assert measure(d / "check", (1, b"", b""), stdin=fd) == [ZERO]
        finally:
            os.close(fd)
        for count in (0, 17):
            assert not measure(d / "check-series", ARGUMENTS, *(["missing"] * count))

    directory = root / "files"
    directory.mkdir()
    answers = {"missing": b"1\n", "directory": b"1\n"}
    (directory / "directory").mkdir()
    samples = {"missing": [ZERO, ZERO], "directory": [ZERO, ZERO]}

    def batch(names):
        failed = any(answers[key] == b"1\n" for key in names)
        expected = (int(failed), b"".join(answers[key] for key in names), b"")
        return [measure(d / "check-series", expected, *(directory / key for key in names))
                for d in hosts]

    for name, raw, code in cases(docs):
        (directory / name).write_bytes(raw)
        expected = invoke(kit / "emit", raw, FLAG)
        validate(raw, code, "emit", expected)
        reference = point(emit, raw, expected, detail=True)
        p = sp.run([kit / "check"], input=raw, capture_output=True, timeout=30)
        single = (p.returncode, p.stdout, p.stderr)
        assert single == (expected[0], b"", expected[2])
        answers[name] = p.stderr or b"0\n"
        for app in ("check", "check-series"):
            rows = ([measure(d / app, single, input=raw) for d in hosts]
                    if app == "check" else batch([name]))
            ((a,), (b,)) = rows
            compare(name, len(raw), reference, a, b)
            if app == "check-series":
                samples[name] = [a, b]
            yield app, name, 1, len(raw), *b[:4], *stats([a]), *stats([b])

    groups = {
        "mixed": ["generator", "cycle", "missing", "small", "late", "utf8", "directory",
                  "early", "oversize", "hidden_cycle", "small", "empty", "split_check"],
        "alternate": ["dense_error", "small"] * 8,
        "repeat": ["generator"] * 16,
    }
    for group, names in groups.items():
        a, b = batch(names)
        for i, rows in enumerate((a, b)):
            assert rows == [samples[name][i] for name in names]
        yield "check-series", group, len(names), *([""] * 5), *stats(a), *stats(b)


def run(builds, kits, new):
    docs = inputs("split")
    source = (builds / TAGS[0] / "b/check.nova").read_bytes()
    docs["split_check"] = source, "ok"
    output = StringIO()
    writer = csv.writer(output, lineterminator="\n")
    metrics = "calls sum peak calloc_calls calloc_bytes mmap_calls mmap_bytes".split()
    writer.writerow(["tag", "app", "input", "modules", "bytes", "tokens", "nodes", "heads", "graph",
                     *(f"{key}_{v}" for v in "ab" for key in metrics)])
    reference = None
    with TemporaryDirectory() as work:
        for tag in TAGS:
            assert (builds / tag / "b/check.nova").read_bytes() == source
            rows = list(audit(Path(work) / tag, builds / tag, kits / tag, tag, docs))
            assert reference is None or rows == reference
            reference = rows
            writer.writerows((tag, *row) for row in rows)
            print(tag, len(rows), "rows, allocation checks passed", flush=True)
    data = output.getvalue().encode()
    if new:
        with new.open("xb") as file:
            file.write(data)
    print("sha256", sha256(data).hexdigest())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("builds", type=Path)
    parser.add_argument("kits", type=Path)
    parser.add_argument("--new", type=Path, help="write the verified table to a new CSV")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.new and args.new.exists():
        parser.error("--new requires an unused file name")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    run(args.builds.resolve(), args.kits.resolve(), args.new)
