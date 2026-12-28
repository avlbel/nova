"""Direct pairs to the same GCC reference. Run in a private, single-threaded process."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import local_scan
import native
import local_time
from local_time import rt, SEEDS
from cases import digest

ROOT = local_scan.ROOT / "languages"
EXTRA = ("cpp", "rust", "goose", "safe", "fast", "blood")
MODES = ("c", *EXTRA, *local_scan.MODES)
PAIRS = tuple((mode, "c") for mode in MODES)
TOOLS = ("gcc", "g++", "clang", "rustc", "goose", "zig", "blood", "size", "ld")
BUILD, COLLECT = rt.build, rt.collect


def sources():
    return {(task, mode): src if mode in local_scan.MODES else native.foreign.source(task, mode)
            for task, src in local_time.PROGRAMS.items() for mode in MODES}


def external(task, mode, source):
    unit = digest(source)
    return dict(task=task, mode=mode, decision="", trace="", source=unit,
                unit=unit, emitted=unit, c_bytes=0)


def expected(apps):
    rows = {}
    for (task, mode), source in apps.items():
        if mode in EXTRA:
            row = external(task, mode, source)
        else:
            row = local_time.identity(task, mode, source, *local_time.generate(source, mode))
        rows[task, mode] = row
    for task in rt.TASKS:
        variants = [rows[task, mode] for mode in local_scan.MODES]
        assert len({(r["source"], r["trace"]) for r in variants}) == 1
        assert len({r["unit"] for r in variants}) == len(variants)
    return rows


def build(folder, cc, task, mode, source, probes, *, san, timed):
    if mode not in EXTRA:
        return BUILD(folder, cc, task, mode, source, probes, san=san, timed=timed)
    assert cc == "gcc" and not (san and timed)
    folder.mkdir()
    flags = native.FLAGS + (native.SAN if san else [])
    defines = ["-D"+mode.upper()] if mode in ("goose", "blood") else []
    spans = {}

    def phase(name, fn, *args):
        if timed:
            cpu = native.cpu_time()
            begin = rt.perf_counter_ns()
        value = fn(*args)
        if timed:
            spans[name+"_ns"] = rt.perf_counter_ns()-begin
            spans[name+"_cpu_ns"] = native.cpu_time()-cpu
        return value

    def gcc(*args):
        rt.sp.run([cc, *flags, "-std=c11", *args], cwd=folder, check=True)

    if timed:
        start = rt.perf_counter_ns()
    text = native.foreign.source(task, mode)
    if timed:
        spans["emit_ns"] = rt.perf_counter_ns()-start
    assert text == source

    def rendered(t, m):
        assert (t, m) == (task, mode)
        return text

    # foreign.build asks for the source again. Supply exactly the rendering timed above.
    with patch.object(native.foreign, "source", rendered):
        args = phase("object", native.foreign.build, folder, task, mode, flags, san)
    phase("driver", gcc, *defines, f"-DWIDTH={len(native.FIELDS[task])}", "-I.",
          "-c", native.DRIVER, "-o", "driver.o")
    phase("link", gcc, "driver.o", *args, "-o", "app")
    if timed:
        spans["build_ns"] = rt.perf_counter_ns()-start
    exe = folder/"app"
    first = rt.sp.run([exe], input=probes[-2], capture_output=True, check=True)
    assert not first.stderr and first.stdout == bytes(16), first.stderr[:500]
    if timed:
        spans["first_ns"] = rt.perf_counter_ns()-start
    for raw in probes[:-2] + probes[-1:]:
        native.invoke(exe, raw, timed=False)
    row = external(task, mode, text)
    if timed:
        obj = folder/("work.a" if mode == "blood" else "work.o")
        row.update(spans, object_size=obj.stat().st_size, object_text=rt.text_size(obj),
                   object_hash=digest(obj.read_bytes()), size=exe.stat().st_size,
                   text=rt.text_size(exe), binary=digest(exe.read_bytes()))
    return dict(cc=cc, **row)


def environment():
    host = native.environment(False)
    host["flags"] = host.pop("features")
    for tool in ("size", "ld"):
        host["versions"][tool] = rt.sp.check_output([tool, "--version"], text=True).splitlines()[0]
    return host


def metadata(seed):
    return dict(local_time.wide.metadata(seed), foreign=native.foreign.meta())


def collect(target, seed, *, san=False):
    supported = (*native.foreign.SANITIZABLE, *local_scan.MODES)
    modes = tuple(m for m in MODES if not san or m in supported)
    with patch.object(rt, "MODES", modes):
        COLLECT(target, seed, san=san)


@contextmanager
def experiment():
    with local_time.experiment(), patch.multiple(
        rt, CC=("gcc",), TOOLS=TOOLS, MODES=MODES, PAIRS=PAIRS, compare=SimpleNamespace(ROOT=ROOT),
        sources=sources, expected_builds=expected, build=build, collect=collect,
        environment=environment, metadata=metadata,
    ):
        yield


if __name__ == "__main__":
    with experiment():
        rt.main()
