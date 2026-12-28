"""Measure eight separate libraries in one application. Default to read-only replay."""
import argparse
from array import array
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import platform
from random import Random
import re
from statistics import median
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import ir01

BUNDLE = Path(ir01.__file__).resolve().parent / "trials" / "bundle"
sys.path.insert(0, str(BUNDLE))
import foreign
import judge
import native
from cases import checked_kit, correct, digest

CC = ("gcc", "clang")
TASKS, ORDERS = native.TASKS, native.ORDERS
SEEDS = (201731, 201732)
ROUNDS, REPS = 32, 1024
FLAGS = ["-O3", "-march=native"]
EXTERNAL = {"cpp": "cpp", "rust": "rust", "goose": "goose",
            "zig_safe": "safe", "zig_fast": "fast", "blood": "blood"}
TOOLS = {"gcc": ("gcc", "size", "g++", "rustc", "goose", "zig", "blood"), "clang": ("clang", "size")}
FILES = ("inputs.csv", "builds.csv", "timing.csv", "env.json")


class Pair(NamedTuple):
    ns_c: int
    ns_app: int
    peak_c: int
    peak_app: int
    flip: int

    @property
    def ratio(self):
        return self.ns_app / self.ns_c


@dataclass
class Series:
    pairs: dict = field(default_factory=dict)     # (cc, task, mode, order) -> list[Pair]
    builds: dict = field(default_factory=dict)    # (cc, task, mode) -> build record
    noise: set = field(default_factory=set)      # (cc, task, order)
    machine: dict = field(default_factory=dict)   # cc -> environment, without seed


def modes(cc, task):
    assert cc in CC and task in TASKS
    core = ("c", "plain", "desc", "b4", "nova", "opt", "safe", "carry")
    if task == "E":
        core += ("peel", "reload")
    return core + (tuple(EXTERNAL) if cc == "gcc" else ())


def driver():
    text = native.DRIVER.read_text()
    old = "if (n > 4096 || m > 4096 || reps > 128) return 2;"
    assert text.count(old) == 1
    return text.replace(old, old.replace("128", str(REPS)))


def matrix(cc):
    import reference

    data = json.loads(native.PROGRAMS.read_text())
    assert data == {task: [correct(task)] for task in TASKS}
    apps = {}
    for task in TASKS:
        ref = list(foreign.units(task, "c"))
        assert len(ref) == 8 and all(s.count("restrict ") == 2 for s in ref)
        for mode in modes(cc, task):
            if mode == "c":
                source = ref
            elif mode == "plain":
                source = [s.replace("restrict ", "") for s in ref]
            elif mode == "desc":
                source = [reference.c_reference(task, i) for i in range(8)]
            elif mode in EXTERNAL:
                source = foreign.source(task, EXTERNAL[mode])
            else:
                source = data[task][0]
            apps[task, mode] = source
    return apps


def unit(kit, task, mode, i, source):
    if mode in ("c", "plain", "desc"):
        return source
    symbol = ("edge" if task == "E" else "run") + str(i)
    if mode in native.NOVA:
        code = judge.generate(kit, mode, source)
    elif mode == "opt":
        code = ir01.optimize(source, compact=True, library=True)[0].build(True)
    else:
        import lower
        code, decisions = lower.generate(source, mode)
        assert set(decisions) == {symbol} and decisions[symbol]["applied"] is True, decisions
    assert code
    return code + native.BRIDGE.replace("INDEX", str(i)).replace("CALL", symbol)


def text_bytes(folder, files):
    rows = sp.check_output(["size", "-A", "-d", *files], cwd=folder, text=True)
    sizes = [int(cols[1]) for row in rows.splitlines() if (cols := row.split())
             and (cols[0] == ".text" or cols[0].startswith(".text."))]
    assert sum(sizes) > 0
    return sum(sizes)


def build(kit, folder, cc, task, mode, source, san=False):
    """Build the driver and payload afresh. Use blocking waits for trusted compiler jobs."""
    assert mode in modes(cc, task)
    folder.mkdir()
    flags = FLAGS + ([v for v in native.SAN if v != "-no-pie"] if san else [])
    if san and cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]

    def compile_c(*args):
        sp.run([cc, *flags, "-std=c11", *args], check=True, cwd=folder)

    if not san:
        cpu = native.cpu_time()
        start = perf_counter_ns()
    if mode in EXTERNAL:
        args = foreign.build(folder, task, EXTERNAL[mode], flags, san)
    else:
        assert len(source) == 8
        args = []
        for i, text in enumerate(source):
            name = f"lib{i}"
            (folder / (name+".c")).write_text(unit(kit, task, mode, i, text))
            compile_c("-c", name+".c", "-o", name+".o")
            args.append(name+".o")
    defines = ["-D"+mode.upper()] if mode in ("goose", "blood") else []
    (folder/"driver.c").write_text(driver())
    compile_c(*defines, "-I.", "-c", "driver.c", "-o", "driver.o")
    compile_c("driver.o", *args, *(["-no-pie"] if san else []), "-o", "app")
    if san:
        return
    elapsed = perf_counter_ns()-start
    cpu = native.cpu_time()-cpu
    exe = (folder/"app").read_bytes()
    libs = None
    if mode not in EXTERNAL or mode == "cpp":
        assert len(args) == 8 and all(name.endswith(".o") for name in args)
        libs = text_bytes(folder, args)
    return dict(cc=cc, task=task, mode=mode, ns=elapsed, child_ns=cpu,
                text=text_bytes(folder, ["app"]), lib_text=libs,
                size=len(exe), source=native.source_hash(source), binary=digest(exe))


def inputs(seed):
    samples = {}
    for key, (raw, expected, row) in native.inputs(seed).items():
        words = array("Q", raw)
        assert list(words[:4]) == [4096, 4096, 128, 128]
        words[3] = REPS
        raw = words.tobytes()
        samples[key] = raw, expected, dict(row, inputs=digest(raw))
    return samples


def schedule(cc, seed):
    """Each compiler sees the same relative order and flips for all shared cases."""
    rng = Random(seed)
    keys = [(t, m, o) for t in TASKS for m in modes("gcc", t) for o in ORDERS]
    flips = {}
    for key in keys:
        choices = [0, 1]*(ROUNDS//2)
        rng.shuffle(choices)
        flips[key] = choices
    for i in range(ROUNDS):
        rng.shuffle(keys)
        position = 0
        for t, m, order in keys:
            if m in modes(cc, t):
                yield dict(cc=cc, round=i, position=position, task=t, mode=m,
                           order=order, flip=flips[t, m, order][i])
                position += 1


def environment(cc):
    versions = {}
    for tool in TOOLS[cc]:
        option = "version" if tool == "zig" else "--version"
        versions[tool] = sp.check_output([tool, option], text=True).splitlines()[0]
    info = dict(os=platform.platform(), python=platform.python_version(), versions=versions)
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith(("model name", "flags")):
            key, value = line.split(":", 1)
            info.setdefault(key.strip(), value.strip())
    return info


def validate_machine(machine, cc):
    assert set(machine) == {"os", "python", "versions", "model name", "flags"}
    assert set(machine["versions"]) == set(TOOLS[cc])
    for text in [machine[k] for k in machine if k != "versions"] + list(machine["versions"].values()):
        assert isinstance(text, str) and text and not re.search(r"(^|\s|=)/", text)


def same_host(a, b):
    return all(a[k] == b[k] for k in ("os", "python", "model name", "flags"))


def metadata(cc, seed):
    seal = json.loads((BUNDLE / "sealed.json").read_text())
    assert all(digest((BUNDLE/name).read_bytes()) == value for name, value in seal["files"].items())
    return dict(cc=cc, seed=seed, rounds=ROUNDS, reps=REPS, cpu=0, flags=FLAGS, kit=seal["kit"],
                programs=digest(native.PROGRAMS.read_bytes()), bridge=digest(native.BRIDGE),
                original=seal["files"]["driver.c"], driver=digest(driver()),
                foreign=foreign.meta() if cc == "gcc" else {})


def measure(tmp, cc, seed, samples):
    rows = []
    for plan in schedule(cc, seed):
        task = plan["task"]
        raw, expected, _ = samples[task, plan["order"]]
        times, peaks = [0, 0], [0, 0]
        for j in (plan["flip"], 1-plan["flip"]):
            mode = plan["mode"] if j else "c"
            exe = tmp/f"{task}_{mode}"/"app"
            times[j], peaks[j] = native.invoke(exe, raw, expected, timed=True)
        rows.append(dict(**plan, ns_c=times[0], ns_app=times[1], peak_c=peaks[0], peak_app=peaks[1]))
    return rows


def collect(kit, folder, second, cc, san=False):
    if not __debug__:
        raise RuntimeError("keep assertions enabled")
    seed = SEEDS[second]
    env = metadata(cc, seed)
    assert checked_kit(kit) == env["kit"]
    os.sched_setaffinity(0, {0})
    if san:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    else:
        folder = Path(folder)
        previous = Series()
        if folder.exists():
            other, = (c for c in CC if c != cc)
            files = {f.name for f in folder.iterdir()}
            if files:
                if files != {other+"-"+f for f in FILES}:
                    raise FileExistsError("need a fresh directory or the other complete profile")
                replay_profile(folder, second, other, previous)
        env["machine"] = environment(cc)
        validate_machine(env["machine"], cc)
        assert all(same_host(host, env["machine"]) for host in previous.machine.values())
    samples = inputs(seed)
    probes = {t: list(native.checks(t, samples)) for t in TASKS}
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        rows = []
        count = 0
        for (task, mode), source in matrix(cc).items():
            if san and mode in EXTERNAL and mode not in ("cpp", "goose"):
                continue
            path = tmp/f"{task}_{mode}"
            rows.append(build(kit, path, cc, task, mode, source, san))
            for args in probes[task]:
                native.invoke(path/"app", *args, timed=False)
                count += 1
        print(cc, seed, "checked", len(rows), "builds", count, "probes", flush=True)
        if san:
            return
        timings = measure(tmp, cc, seed, samples)
    folder.mkdir(exist_ok=True)
    env["hashes"] = {}
    for name, records in (("inputs.csv", [r for _, _, r in samples.values()]),
                          ("builds.csv", rows), ("timing.csv", timings)):
        path = folder / (cc+"-"+name)
        native.write(path, records)
        env["hashes"][name] = digest(path.read_bytes())
    with (folder / (cc+"-env.json")).open("x") as dest:
        print(json.dumps(env, indent=2), file=dest)


def replay_profile(folder, second, cc, series):
    seed = SEEDS[second]
    env = json.loads((folder / (cc+"-env.json")).read_text())
    machine = env.pop("machine")
    hashes = env.pop("hashes")
    assert env == metadata(cc, seed)
    validate_machine(machine, cc)
    series.machine[cc] = machine
    data = {}
    assert set(hashes) == set(FILES[:-1])
    for name, checksum in hashes.items():
        path = folder / (cc+"-"+name)
        assert digest(path.read_bytes()) == checksum
        data[name] = native.read(path)
    rows = [r for _, _, r in inputs(seed).values()]
    assert data["inputs.csv"] == [{k: str(v) for k, v in r.items()} for r in rows]

    for ((task, mode), source), row in zip(matrix(cc).items(), data["builds.csv"], strict=True):
        assert (row["cc"], row["task"], row["mode"]) == (cc, task, mode)
        assert row["source"] == native.source_hash(source)
        assert re.fullmatch("[0-9a-f]{64}", row["binary"])
        for k in ("ns", "child_ns", "size", "text"):
            row[k] = int(row[k])
            assert row[k] > 0
        assert row["text"] <= row["size"]
        if mode not in EXTERNAL or mode == "cpp":
            row["lib_text"] = int(row["lib_text"])
            assert row["lib_text"] > 0
        else:
            assert row["lib_text"] == ""
            row["lib_text"] = None
        series.builds[cc, task, mode] = row
    for plan, row in zip(schedule(cc, seed), data["timing.csv"], strict=True):
        assert all(row[k] == str(value) for k, value in plan.items())
        pair = Pair(*(int(row[k]) for k in Pair._fields))
        assert min(pair[:4]) > 0
        key = cc, row["task"], row["mode"], row["order"]
        series.pairs.setdefault(key, []).append(pair)
    for task in TASKS:
        for mode in modes(cc, task):
            for order in ORDERS:
                pairs = series.pairs[cc, task, mode, order]
                assert len(pairs) == ROUNDS and sum(p.flip for p in pairs) == ROUNDS//2
                if mode == "c" and not .95 <= median(p.ratio for p in pairs) <= 1.05:
                    series.noise.add((cc, task, order))


def replay(folder, second: bool):
    """Verify both profiles against their seed, order, inputs, sources and metadata."""
    if not __debug__:
        raise RuntimeError("keep assertions enabled")
    series = Series()
    for cc in CC:
        replay_profile(Path(folder), second, cc, series)
    assert same_host(*series.machine.values())
    return series


def show(series):
    for (cc, task, mode, order), pairs in sorted(series.pairs.items()):
        warning = "noise" if (cc, task, order) in series.noise and mode == "c" else ""
        print(cc, task, mode, order, f"{median(p.ratio for p in pairs):.5f}",
              "KiB", max(p.peak_app for p in pairs), warning)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--new", type=Path)
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--cc", choices=CC)
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if (not __debug__ or bool(args.kit) != bool(args.new or args.sanitize)
            or (args.sanitize and args.new) or (args.second and not args.new)
            or (args.cc and not args.kit)):
        parser.error("keep assertions, use --kit with either --new or --sanitize")
    if args.new and not args.cc and args.new.exists() and any(args.new.iterdir()):
        parser.error("need a fresh directory, or specify the missing profile with --cc")
    if args.kit:
        checked = Series()
        for cc in (args.cc,) if args.cc else CC:
            collect(args.kit.resolve(), args.new, args.second, cc, args.sanitize)
            if args.new:
                replay_profile(args.new, args.second, cc, checked)
        show(checked)
    else:
        first = replay(HERE/"first", False)
        repeat = replay(HERE/"repeat", True)
        assert first.machine == repeat.machine
        for seed, series in zip(SEEDS, (first, repeat), strict=True):
            print("seed", seed)
            show(series)
