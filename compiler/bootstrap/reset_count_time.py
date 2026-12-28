"""Measure checked counters with reset on the exact eight R submissions."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
from random import Random
import re
from statistics import median
import sys
import tempfile
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from versus_c.neighbors import timing as t
from versus_c.neighbors.timing import CC, ORDERS, digest, foreign, native

BOOT = t.BUNDLE.parents[1] / "bootstrap"
SEEDS = (201741, 201742)
ROUNDS = 48
KITS = ("counter", "reset-gcc", "reset-clang")
FILES = ("emit", "check", "prefix.h", "c11.sh")
TABLES = ("inputs.csv", "emitted.csv", "builds.csv", "timing.csv")
RESET = re.compile(r"""^(v[0-9]+)=nv_unsigned\((t[0-9]+)\?\1:0,'\+',\2,"[0-9]+:[0-9]+"\);$""", re.M)
LIMIT = {"random": .95, "grouped": 1.05}


class Pair(NamedTuple):
    ns_base: int
    ns_app: int
    peak_base: int
    peak_app: int
    flip: int

    @property
    def ratio(self):
        return self.ns_app / self.ns_base


@dataclass
class Series:
    machine: dict
    kits: dict
    emitted: list
    builds: dict  # cc, mode
    pairs: dict   # cc, base, mode, order


def programs():
    data = json.loads(native.PROGRAMS.read_text())
    assert data == {task: [t.correct(task)] for task in t.TASKS}
    return {task: group[0] for task, group in data.items()}


def matrix(cc):
    texts = programs()["R"]
    apps = dict(c=list(foreign.units("R", "c")), counter=texts, reset=texts)
    assert len(apps["c"]) == 8 and all(s.count("restrict ") == 2 for s in apps["c"])
    if cc == "gcc":
        apps.update({name: foreign.source("R", mode) for name, mode in t.EXTERNAL.items()})
    return apps


def samples(seed):
    return {k: v for k, v in t.inputs(seed).items() if k[0] == "R"}


def schedule(cc, seed):
    """Shuffle the full round first, then project it to each compiler."""
    assert cc in CC and seed in SEEDS
    rng = Random(seed)
    comparisons = [("counter", "counter"), ("counter", "reset")]
    comparisons.extend(("c", mode) for mode in matrix("gcc"))
    keys = [(a, b, order) for a, b in comparisons for order in ORDERS]
    flips = {}
    for key in keys:
        choices = [0, 1] * (ROUNDS // 2)
        rng.shuffle(choices)
        flips[key] = choices
    for i in range(ROUNDS):
        rng.shuffle(keys)
        position = 0
        for key in keys:
            base, mode, order = key
            if cc == "gcc" or mode not in t.EXTERNAL:
                yield dict(cc=cc, round=i, position=position, base=base, mode=mode,
                           order=order, flip=flips[key][i])
                position += 1


def prefix():
    return b"".join((BOOT/name).read_bytes() for name in
                    ("../runtime01.h", "emit_runtime.h", "arithmetic_runtime.h", "views_runtime.h"))


def manifest(files):
    return "".join(f"{files[name]}  {name}\n" for name in FILES).encode()


def inspect_kit(kit):
    data = (kit/"SHA256SUMS").read_bytes()
    files = {name: digest((kit/name).read_bytes()) for name in FILES}
    assert data == manifest(files), kit
    for name in ("emit", "check"):
        assert os.access(kit/name, os.X_OK)
    return dict(files=files, manifest=digest(data), emit_bytes=(kit/"emit").stat().st_size)


def validate_kits(kits):
    assert set(kits) == set(KITS)
    for record in kits.values():
        assert set(record) == {"files", "manifest", "emit_bytes"}
        assert type(record["emit_bytes"]) is int and record["emit_bytes"] > 0
        files = record["files"]
        assert set(files) == set(FILES)
        assert all(re.fullmatch("[0-9a-f]{64}", v) for v in files.values())
        assert digest(manifest(files)) == record["manifest"]
        assert files["prefix.h"] == digest(prefix())
        assert files["c11.sh"] == digest((BOOT/"c11.sh").read_bytes())
    assert len({r["files"]["emit"] for r in kits.values()}) == len(KITS)


def check_emission(task, old, gcc, clang):
    assert old and gcc and gcc == clang
    if task == "E":
        assert old == gcc
    else:
        assert task == "R" and old != gcc and not RESET.search(old)
        matches = RESET.findall(gcc)
        assert len(matches) == 1
        branch = "if(" + matches[0][1] + "){"
        assert branch in old.splitlines() and branch not in gcc.splitlines()


def emit(kits):
    """Compare actual c11.sh outputs byte for byte before building either profile."""
    rows, bodies = [], {}
    for task, texts in programs().items():
        for i, text in enumerate(texts):
            code = {key: t.judge.generate(kits[key], "b4", text) for key in KITS}
            check_emission(task, *(code[k] for k in KITS))
            assert all(s.encode().startswith(prefix()) for s in code.values())
            rows.append(dict(task=task, index=i, source=digest(text),
                             **{k: digest(v) for k, v in code.items()}))
            if task == "R":
                bodies[i] = code
    return rows, bodies


def build(kits, bodies, folder, cc, mode, source, san):
    key = {"counter": "counter", "reset": "reset-"+cc}.get(mode)
    row = t.build(kits.get(key), folder, cc, "R", "b4" if key else mode, source, san)
    if key:
        for i in range(8):
            bridge = native.BRIDGE.replace("INDEX", str(i)).replace("CALL", f"run{i}")
            assert (folder/f"lib{i}.c").read_bytes() == (bodies[i][key] + bridge).encode()
        if not san:
            row["mode"] = mode
    return row


def measure(tmp, cc, seed, inputs):
    for plan in schedule(cc, seed):
        raw, expected, _ = inputs["R", plan["order"]]
        ns, peak = [0, 0], [0, 0]
        for j in (plan["flip"], 1-plan["flip"]):
            exe = tmp/plan["mode" if j else "base"]/"app"
            ns[j], peak[j] = native.invoke(exe, raw, expected, timed=True)
        yield dict(**plan, ns_base=ns[0], ns_app=ns[1], peak_base=peak[0], peak_app=peak[1])


def metadata(seed):
    assert t.REPS == 1024 and t.FLAGS == ["-O3", "-march=native"]
    # Reuse the sealed P3 sources and driver. Its five-file owner kit is unrelated.
    env = t.metadata("gcc", seed)
    del env["kit"], env["cc"]
    return dict(env, rounds=ROUNDS, compilers=list(CC), task="R")


def validate_machine(machine):
    assert set(machine) == set(CC)
    for cc in CC:
        t.validate_machine(machine[cc], cc)
    assert t.same_host(*machine.values())
    versions = json.loads((t.HERE/"first"/"gcc-env.json").read_text())["machine"]["versions"]
    for tool in ("g++", "rustc", "goose", "zig", "blood"):
        assert machine["gcc"]["versions"][tool] == versions[tool], tool


def collect(kits, folder, second=False, san=False):
    if not __debug__ or san != (folder is None) or (san and second):
        raise ValueError("use assertions and choose one of --new or --sanitize")
    if folder is not None:
        folder.mkdir()  # Reserve a fresh directory before touching the kits.
    seed = SEEDS[second]
    env = metadata(seed)
    env["kits"] = {key: inspect_kit(path) for key, path in kits.items()}
    validate_kits(env["kits"])
    os.sched_setaffinity(0, {0})
    if san:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    else:
        env["machine"] = {cc: t.environment(cc) for cc in CC}
        validate_machine(env["machine"])
    emitted, bodies = emit(kits)
    inputs = samples(seed)
    probes = list(native.checks("R", inputs))
    builds, timings = [], []
    for cc in CC:
        with tempfile.TemporaryDirectory() as work:
            tmp = Path(work)
            count = 0
            for mode, source in matrix(cc).items():
                if san and mode in t.EXTERNAL and mode not in ("cpp", "goose"):
                    continue
                path = tmp/mode
                row = build(kits, bodies, path, cc, mode, source, san)
                for args in probes:
                    native.invoke(path/"app", *args, timed=False)
                count += 1
                if not san:
                    builds.append(row)
            print(cc, seed, "checked", count, "builds", count*len(probes), "probes", flush=True)
            if not san:
                timings.extend(measure(tmp, cc, seed, inputs))
    assert env["kits"] == {key: inspect_kit(path) for key, path in kits.items()}
    if san:
        return
    env["hashes"] = {}
    tables = ([row for _, _, row in inputs.values()], emitted, builds, timings)
    for name, rows in zip(TABLES, tables, strict=True):
        native.write(folder/name, rows)
        env["hashes"][name] = digest((folder/name).read_bytes())
    with (folder/"env.json").open("x") as out:
        print(json.dumps(env, indent=2), file=out)


def replay(folder, second=False):
    if not __debug__:
        raise RuntimeError("keep assertions enabled")
    seed = SEEDS[second]
    env = json.loads((folder/"env.json").read_text())
    machine, kits, hashes = (env.pop(k) for k in ("machine", "kits", "hashes"))
    assert env == metadata(seed)
    validate_machine(machine)
    validate_kits(kits)
    assert set(hashes) == set(TABLES)
    for name in TABLES:
        assert digest((folder/name).read_bytes()) == hashes[name]
    rows = [r for _, _, r in samples(seed).values()]
    assert native.read(folder/"inputs.csv") == [{k: str(v) for k, v in row.items()} for row in rows]
    emitted = native.read(folder/"emitted.csv")
    texts = [(task, i, s) for task, src in programs().items() for i, s in enumerate(src)]
    for (task, i, s), row in zip(texts, emitted, strict=True):
        assert set(row) == {"task", "index", "source", *KITS}
        assert (row["task"], row["index"], row["source"]) == (task, str(i), digest(s))
        assert all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in KITS)
        assert row["reset-gcc"] == row["reset-clang"]
        assert (row["counter"] == row["reset-gcc"]) == (task == "E")
    builds, pairs = {}, {}
    apps = ((cc, mode, src) for cc in CC for mode, src in matrix(cc).items())
    for (cc, mode, src), row in zip(apps, native.read(folder/"builds.csv"), strict=True):
        assert set(row) == {"cc", "task", "mode", "ns", "child_ns", "size", "text",
                            "lib_text", "source", "binary"}
        assert (row["cc"], row["task"], row["mode"]) == (cc, "R", mode)
        assert row["source"] == native.source_hash(src)
        assert re.fullmatch("[0-9a-f]{64}", row["binary"])
        for k in ("ns", "child_ns", "size", "text"):
            row[k] = int(row[k])
            assert row[k] > 0
        assert row["text"] <= row["size"]
        if mode not in t.EXTERNAL or mode == "cpp":
            row["lib_text"] = int(row["lib_text"])
            assert row["lib_text"] > 0
        else:
            assert not row["lib_text"]
            row["lib_text"] = None
        builds[cc, mode] = row
    plans = (p for cc in CC for p in schedule(cc, seed))
    for plan, row in zip(plans, native.read(folder/"timing.csv"), strict=True):
        assert set(row) == set(plan) | set(Pair._fields)
        assert all(row[k] == str(v) for k, v in plan.items())
        pair = Pair(*(int(row[k]) for k in Pair._fields))
        assert min(pair[:4]) > 0
        key = row["cc"], row["base"], row["mode"], row["order"]
        pairs.setdefault(key, []).append(pair)
    for group in pairs.values():
        assert len(group) == ROUNDS and sum(p.flip for p in group) == ROUNDS//2
    return Series(machine, kits, emitted, builds, pairs)


def show(series):
    for key, kit in series.kits.items():
        print(key, "emit_bytes", kit["emit_bytes"])
    print("cc mode build_ms child_ms size text lib_text")
    for (cc, mode), row in series.builds.items():
        print(cc, mode, f"{row['ns']/1e6:.3f}", f"{row['child_ns']/1e6:.3f}",
              row["size"], row["text"], row["lib_text"] or "-")
    print("cc base mode order ratio AB BA base_us app_us base_KiB app_KiB")
    for key, pairs in sorted(series.pairs.items()):
        print(*key, f"{median(p.ratio for p in pairs):.5f}",
              *(f"{median(p.ratio for p in pairs if p.flip == f):.5f}" for f in (0, 1)),
              *(f"{median(p[j] for p in pairs)/t.REPS/1000:.3f}" for j in (0, 1)),
              *(max(p[j] for p in pairs) for j in (2, 3)))


def verdict(first, repeat):
    assert first.machine == repeat.machine and first.kits == repeat.kits
    assert first.emitted == repeat.emitted
    controls = gain = speed = memory = True
    for run in (first, repeat):
        for (_, base, mode, order), pairs in run.pairs.items():
            ratio = median(p.ratio for p in pairs)
            if base == mode:
                controls &= .95 <= ratio <= 1.05
            elif mode == "reset":
                memory &= max(p.peak_app for p in pairs) <= 32768
                if base == "counter":
                    gain &= ratio <= LIMIT[order]
                else:
                    speed &= ratio <= 1.10
    return dict(controls=controls, vs_counter=gain, vs_c=speed, memory=memory)


def report(root):
    runs = [replay(root/name, second) for second, name in enumerate(native.SERIES)]
    result = verdict(*runs)
    for seed, run in zip(SEEDS, runs, strict=True):
        print("seed", seed)
        show(run)
    for key, row in runs[0].builds.items():
        print("same_elf", *key, row["binary"] == runs[1].builds[key]["binary"])
    print("both series", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in KITS:
        parser.add_argument("--"+key, type=Path, metavar="KIT")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--new", type=Path, metavar="DIR")
    action.add_argument("--sanitize", action="store_true")
    parser.add_argument("--second", action="store_true")
    args = parser.parse_args()
    kits = {k: getattr(args, k.replace("-", "_")) for k in KITS}
    if (not __debug__ or (args.second and not args.new)
            or any(bool(path) != bool(args.new or args.sanitize) for path in kits.values())):
        parser.error("keep assertions, use all three kits with --new [--second] or --sanitize")
    if args.new or args.sanitize:
        collect({k: p.resolve() for k, p in kits.items()}, args.new, args.second, args.sanitize)
        if args.new:
            show(replay(args.new, args.second))
    else:
        report(HERE/"reset-results")
