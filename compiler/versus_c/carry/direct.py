"""Direct paired measurements for bundle E. Read both archives by default."""
import argparse
import json
import os
from pathlib import Path
import platform
from random import Random
import re
from statistics import median
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import ir01
import manual

# timing.unit imports the prototype from its own directory.
sys.path.insert(0, str(Path(ir01.__file__).resolve().parent / "versus_c" / "neighbors"))
from versus_c.neighbors import timing as t
from versus_c.neighbors.timing import CC, FILES, ORDERS, REPS, Pair, Series, digest, native

SEEDS = (201761, 201762)
ROUNDS = 48
BASES = manual.MODES
NOVA = ("opt", "safe", "reload")
COMPARISONS = tuple((base, mode) for base in BASES
                    for mode in dict.fromkeys((base, "c", *NOVA)))


def matrix():
    texts = json.loads(native.PROGRAMS.read_text())["E"]
    assert texts == [t.correct("E")]
    apps = {name: manual.units(name) for name in BASES}
    assert apps["c"] == list(t.foreign.units("E", "c"))
    for name in NOVA:
        assert all(name in t.modes(cc, "E") for cc in CC)
        apps[name] = texts[0]
    assert all(len(sources) == 8 for sources in apps.values())
    return apps


def inputs(seed):
    return {k: v for k, v in t.inputs(seed).items() if k[0] == "E"}


def schedule(cc, seed):
    assert cc in CC and seed in SEEDS
    rng = Random(seed)
    keys = [(a, b, order) for a, b in COMPARISONS for order in ORDERS]
    flips = {}
    for key in keys:
        choices = [0, 1]*(ROUNDS//2)
        rng.shuffle(choices)
        flips[key] = choices
    for i in range(ROUNDS):
        rng.shuffle(keys)
        for j, key in enumerate(keys):
            base, mode, order = key
            yield dict(cc=cc, round=i, position=j, base=base, mode=mode,
                       order=order, flip=flips[key][i])


def metadata(cc, seed):
    assert REPS == 1024 and t.FLAGS == ["-O3", "-march=native"]
    seal = json.loads((t.BUNDLE/"sealed.json").read_text())
    for name, value in seal["files"].items():
        assert digest((t.BUNDLE/name).read_bytes()) == value, name
    return dict(task="E", cc=cc, seed=seed, rounds=ROUNDS, reps=REPS, cpu=0,
                flags=t.FLAGS, programs=digest(native.PROGRAMS.read_bytes()),
                original=seal["files"]["driver.c"], driver=digest(t.driver()),
                bridge=digest(native.BRIDGE))


def environment(cc):
    versions = {tool: sp.check_output([tool, "--version"], text=True).splitlines()[0]
                for tool in (cc, "size")}
    info = dict(os=platform.platform(), python=platform.python_version(), versions=versions)
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith(("model name", "flags")):
            key, value = line.split(":", 1)
            info.setdefault(key.strip(), value.strip())
    return info


def validate_machine(machine, cc):
    assert set(machine) == {"os", "python", "versions", "model name", "flags"}
    assert set(machine["versions"]) == {cc, "size"}
    for text in [machine[k] for k in machine if k != "versions"] + list(machine["versions"].values()):
        assert isinstance(text, str) and text and not re.search(r"(^|\s|=)/", text)


def build(folder, cc, mode, source, san=False):
    # All four hand-written variants use the unmodified C path. Keep the actual label.
    path = "c" if mode in BASES else mode
    row = t.build(None, folder, cc, "E", path, source, san)
    assert (folder/"driver.c").read_bytes() == t.driver().encode()
    if not san:
        emitted = [(folder/f"lib{i}.c").read_text() for i in range(8)]
        return dict(row, mode=mode, emitted=native.source_hash(emitted))


def measure(tmp, cc, seed, samples):
    for plan in schedule(cc, seed):
        raw, expected, _ = samples["E", plan["order"]]
        ns, peak = [0, 0], [0, 0]
        for j in (plan["flip"], 1-plan["flip"]):
            exe = tmp/plan["mode" if j else "base"]/"app"
            ns[j], peak[j] = native.invoke(exe, raw, expected, timed=True)
        yield dict(**plan, ns_c=ns[0], ns_app=ns[1], peak_c=peak[0], peak_app=peak[1])


def collect(folder, second, cc, san=False):
    if not __debug__ or san != (folder is None) or (san and second):
        raise ValueError("use assertions and choose one of --new or --sanitize")
    seed = SEEDS[second]
    env = metadata(cc, seed)
    if san:
        os.environ["ASAN_OPTIONS"] = "detect_leaks=0"
    else:
        folder = Path(folder)
        folder.mkdir(exist_ok=True)
        previous = Series()
        files = {f.name for f in folder.iterdir()}
        if files:
            other, = (c for c in CC if c != cc)
            if files != {other+"-"+f for f in FILES}:
                raise FileExistsError("need a fresh directory or the other complete profile")
            replay_profile(folder, second, other, previous)
        os.sched_setaffinity(0, {0})
        env["machine"] = environment(cc)
        validate_machine(env["machine"], cc)
        assert all(t.same_host(host, env["machine"]) for host in previous.machine.values())
    samples = inputs(seed)
    probes = list(native.checks("E", samples))
    with TemporaryDirectory() as work:
        tmp = Path(work)
        rows = []
        for mode, source in matrix().items():
            rows.append(build(tmp/mode, cc, mode, source, san))
            for args in probes:
                native.invoke(tmp/mode/"app", *args, timed=False)
        print(cc, seed, "checked", len(rows), "builds", len(rows)*len(probes), "probes", flush=True)
        if san:
            return
        timings = list(measure(tmp, cc, seed, samples))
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
    machine, hashes = env.pop("machine"), env.pop("hashes")
    assert env == metadata(cc, seed)
    validate_machine(machine, cc)
    series.machine[cc] = machine
    data = {}
    assert set(hashes) == set(FILES[:-1])
    for name, checksum in hashes.items():
        path = folder / (cc+"-"+name)
        assert digest(path.read_bytes()) == checksum, path
        data[name] = native.read(path)
    rows = [r for _, _, r in inputs(seed).values()]
    assert data["inputs.csv"] == [{k: str(v) for k, v in r.items()} for r in rows]

    for (mode, source), row in zip(matrix().items(), data["builds.csv"], strict=True):
        assert set(row) == {"cc", "task", "mode", "ns", "child_ns", "size", "text",
                            "lib_text", "source", "emitted", "binary"}
        assert (row["cc"], row["task"], row["mode"]) == (cc, "E", mode)
        assert row["source"] == native.source_hash(source)
        emitted = source if mode in BASES else [
            t.unit(None, "E", mode, i, text) for i, text in enumerate(source)]
        assert row["emitted"] == native.source_hash(emitted), mode
        assert re.fullmatch("[0-9a-f]{64}", row["binary"])
        for k in ("ns", "child_ns", "size", "text", "lib_text"):
            row[k] = int(row[k])
            assert row[k] > 0
        assert row["text"] <= row["size"]
        series.builds[cc, mode] = row
    for plan, row in zip(schedule(cc, seed), data["timing.csv"], strict=True):
        assert set(row) == set(plan) | set(Pair._fields)
        assert all(row[k] == str(v) for k, v in plan.items())
        pair = Pair(*(int(row[k]) for k in Pair._fields))
        assert min(pair[:4]) > 0
        key = cc, row["base"], row["mode"], row["order"]
        series.pairs.setdefault(key, []).append(pair)
    for base, mode in COMPARISONS:
        for order in ORDERS:
            pairs = series.pairs[cc, base, mode, order]
            assert len(pairs) == ROUNDS and sum(p.flip for p in pairs) == ROUNDS//2
            if base == mode and not .95 <= median(p.ratio for p in pairs) <= 1.05:
                series.noise.add((cc, base, order))


def replay(folder, second=False):
    """Pairs are keyed by (cc, base, mode, order), builds by (cc, mode)."""
    if not __debug__:
        raise RuntimeError("keep assertions enabled")
    series = Series()
    for cc in CC:
        replay_profile(Path(folder), second, cc, series)
    assert t.same_host(*series.machine.values())
    return series


def both(first, repeat):
    runs = replay(first, False), replay(repeat, True)
    assert runs[0].machine == runs[1].machine
    for key, row in runs[0].builds.items():
        for k in ("source", "emitted", "binary", "size", "text", "lib_text"):
            assert row[k] == runs[1].builds[key][k], (key, k)
    return runs


def show(series):
    print("cc mode build_ms child_ms size text lib_text")
    for (cc, mode), row in series.builds.items():
        print(cc, mode, f"{row['ns']/1e6:.3f}", f"{row['child_ns']/1e6:.3f}",
              row["size"], row["text"], row["lib_text"])
    print("cc base mode order ratio AB BA base_us app_us base_KiB app_KiB control")
    for key, pairs in sorted(series.pairs.items()):
        cc, base, mode, order = key
        print(*key, f"{median(p.ratio for p in pairs):.5f}",
              *(f"{median(p.ratio for p in pairs if p.flip == f):.5f}" for f in (0, 1)),
              *(f"{median(p[j] for p in pairs)/REPS/1000:.3f}" for j in (0, 1)),
              *(max(p[j] for p in pairs) for j in (2, 3)),
              "noise" if (cc, base, order) in series.noise else "ok")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--new", type=Path, metavar="DIR")
    action.add_argument("--sanitize", action="store_true")
    action.add_argument("--replay", type=Path, nargs=2, metavar=("FIRST", "REPEAT"))
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--cc", choices=CC)
    args = parser.parse_args()
    if not __debug__ or (args.second and not args.new) or (args.cc and not (args.sanitize or args.new)):
        parser.error("keep assertions, use --second with --new, --cc with --new or --sanitize")
    if args.new and not args.cc and args.new.exists() and any(args.new.iterdir()):
        parser.error("need a fresh directory, or specify the missing profile with --cc")
    if args.new or args.sanitize:
        checked = Series()
        for cc in (args.cc,) if args.cc else CC:
            collect(args.new, args.second, cc, args.sanitize)
            if args.new:
                replay_profile(args.new, args.second, cc, checked)
        if args.new:
            show(checked)
    else:
        paths = args.replay or (HERE/"first", HERE/"repeat")
        for seed, series in zip(SEEDS, both(*paths), strict=True):
            print("seed", seed)
            show(series)
