"""One-shot builds of W. Cold means a new private build cache, not a cold OS."""
from argparse import ArgumentParser
import csv
from itertools import chain, permutations
import json
from pathlib import Path
import os
from random import Random
import shutil
from statistics import median
import subprocess as sp
from tempfile import TemporaryDirectory
import time

from judge import data, trial
from measure import HERE, digest, run, system
from model import cases, expected, long_cases

NAMES = ("nova", "b4", "go")
MODES = ("cold", "repeat", "control")
SEEDS = (10201, 10202)
LIMIT = 192 * 1024**2
FIELDS = "seed round position tool mode ns rss_kib elf_bytes elf_sha256 cache_bytes cache_allocated".split()
GO_FLAGS = ["build", "-trimpath", "-buildvcs=false", "-ldflags=-buildid=",
            "-o", "program", "stream.go", "task.go"]
GO_ENV = dict(GOMAXPROCS="2", CGO_ENABLED="0", GOENV="off", GO111MODULE="off",
              GOWORK="off", GOTOOLCHAIN="local", GOPROXY="off", GOSUMDB="off", GOFLAGS="")
SOURCES = {"wc.nova": (HERE.parent/"wc.nova").read_bytes(),
           "stream.go": (HERE/"ports/go/stream.go").read_bytes(),
           "task.go": b"package main\nconst task = 4\nconst block = 4096\n"}
METER = HERE.parents[1]/"bootstrap/driver_meter.c"
PROBE = b"Z"*4095 + b"\x00\xff\t\nend"


def schedule():
    for seed in SEEDS:
        orders = list(permutations(NAMES)) * 2
        Random(seed).shuffle(orders)
        for i, order in enumerate(orders):
            for pos, name in enumerate(order):
                yield seed, i, pos, name


def baselines():
    rows = (HERE/"verified.jsonl").read_text().splitlines()
    hashes = {r["variant"]: r["sha256"] for r in map(json.loads, rows) if r["task"] == "W"}
    return dict(nova=hashes["nova"], b4=hashes["owner"], go=hashes["go"])


def footprint(root, sampling=False):
    """Count regular file bytes and allocated blocks, including directories."""
    size = allocated = 0
    seen = set()
    for folder, _, files in os.walk(root, followlinks=not sampling):
        for path in [Path(folder), *(Path(folder)/f for f in files)]:
            try:
                st = path.stat()
            except FileNotFoundError:
                if sampling:  # compiler temporaries can disappear between list and stat
                    continue
                raise
            key = st.st_dev, st.st_ino
            if key not in seen:
                allocated += st.st_blocks * 512
                if path != Path(folder):
                    size += st.st_size
                seen.add(key)
    return size, allocated


def prepare(root, exe, name):
    (root/"cache").mkdir()
    (root/"tmp").mkdir()
    env = dict(os.environ, HOME=str(root), TMPDIR=str(root/"tmp"),
               XDG_CACHE_HOME=str(root/"cache"), LC_ALL="C")
    if name == "go":
        for path in ("stream.go", "task.go"):
            (root/path).write_bytes(SOURCES[path])
        env.update(GO_ENV, GOCACHE=str(root/"cache"), GOPATH=str(root/"gopath"),
                   GOTMPDIR=str(root/"tmp"))
        return [exe, *GO_FLAGS], env
    (root/"wc.nova").write_bytes(SOURCES["wc.nova"])
    opts = ["--stream"] if name == "nova" else []
    return [exe, *opts, "-o", "program", "wc.nova"], env


def validate(program, sha):
    raw = program.read_bytes()
    assert raw.startswith(b"\x7fELF") and digest(raw) == sha, (len(raw), digest(raw), sha)
    assert run([program], input=PROBE) == expected("wc", PROBE)
    return len(raw)


def preflight(parent, exe, name, sha):
    """Separate disk sampling and full output verification, outside the timed run."""
    with TemporaryDirectory(dir=parent) as work:
        root = Path(work)
        args, env = prepare(root, exe, name)
        peak = 0
        with (root/"log").open("wb") as stream:
            with sp.Popen(args, cwd=root, env=env, stdout=stream, stderr=stream) as p:
                while p.poll() is None:
                    peak = max(peak, footprint(root, sampling=True)[1])
                    time.sleep(.01)
        assert not p.returncode and not (root/"log").stat().st_size, (root/"log").read_bytes()[:400]
        peak = max(peak, footprint(root)[1])
        assert peak <= LIMIT
        program = root/"program"
        size = validate(program, sha)
        a6 = trial(program, data("W", True), all_inputs=True)
        a1 = trial(program, ((k, x, expected("wc", x)) for k, x in chain(cases(), long_cases())),
                   all_inputs=True)
        assert (a6, a1) == (358, 27), (a6, a1)
        return dict(a6=a6, a1=a1, peak_disk=peak, size=size, sha256=sha)


def measure(parent, meter, exe, name, sha):
    with TemporaryDirectory(dir=parent) as work:
        root = Path(work)
        args, env = prepare(root, exe, name)
        program = root/"program"
        for mode in MODES:
            point = root/("record-"+mode)
            assert not program.exists() and not point.exists()
            if mode == "cold":
                assert not any((root/"cache").iterdir())
            result = sp.run([meter, point, *args], env=env, cwd=root, capture_output=True)
            assert (result.returncode, result.stdout, result.stderr) == (0, b"", b""), result
            ns, rss = map(int, point.read_text().split())
            assert min(ns, rss) > 0 and os.sched_getaffinity(0) == {0}
            size = validate(program, sha)
            assert footprint(root)[1] <= LIMIT
            cache, allocated = footprint(root/"cache")
            assert (cache > 0) == (name == "go")
            yield mode, ns, rss, size, sha, cache, allocated
            program.unlink()
    assert not root.exists()


def collect(folder, kits):
    tools = dict(nova=kits/"a3/bin/nova", b4=kits/"b4/bin/nova-stream",
                 go=Path(shutil.which("go")).resolve())
    meta = system()
    meta["revision"] = run(["git", "rev-parse", "HEAD"], cwd=HERE).decode().strip()
    meta["go"] = run([tools["go"], "version"], env=dict(os.environ, **GO_ENV)).decode().strip()
    assert meta["go"] == "go version go1.24.4 linux/amd64"
    meta["tools"] = {name: digest(path.read_bytes()) for name, path in tools.items()}
    meta["inputs"] = {path: digest(raw) for path, raw in SOURCES.items()}
    meta["go_flags"], meta["go_env"] = GO_FLAGS, GO_ENV
    meta["installed_bytes"] = {}
    for name in ("a3", "b4", "b4/lib"):
        run(["sha256sum", "--strict", "--quiet", "-c", "SHA256SUMS"], cwd=kits/name)
        meta["installed_bytes"][name] = footprint(kits/name)[0]
    meta["installed_bytes"]["go"] = footprint(Path(run(
        [tools["go"], "env", "GOROOT"], env=dict(os.environ, **GO_ENV)).decode().strip()))[0]
    folder.mkdir()
    raw = folder/"raw.csv"
    hashes = baselines()
    with TemporaryDirectory(dir=folder) as work:
        base = Path(work)
        assert shutil.disk_usage(base).free > LIMIT
        meter = base/"meter"
        run(["gcc", "-O2", "-std=c11", METER, "-o", meter])
        meta["meter"] = digest(meter.read_bytes())
        meta["preflight"] = {}
        for name in NAMES:
            row = preflight(base, tools[name], name, hashes[name])
            print("verified", name, row, flush=True)
            meta["preflight"][name] = row
        with raw.open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(FIELDS)
            for key in schedule():
                name = key[-1]
                for point in measure(base, meter, tools[name], name, hashes[name]):
                    writer.writerow((*key, *point))
                stream.flush()
                if key[2] == 2:
                    print("finished", key[0], key[1]+1, flush=True)
    meta["raw_sha256"] = digest(raw.read_bytes())
    (folder/"machine.json").write_text(json.dumps(meta, indent=2, sort_keys=True)+"\n")


def load(folder):
    meta = json.loads((folder/"machine.json").read_bytes())
    raw = folder/"raw.csv"
    assert meta["affinity"] == [0] and meta["raw_sha256"] == digest(raw.read_bytes())
    assert meta["inputs"] == {p: digest(data) for p, data in SOURCES.items()}
    assert meta["go_flags"] == GO_FLAGS and meta["go_env"] == GO_ENV
    assert meta["go"] == "go version go1.24.4 linux/amd64"
    fingerprints = baselines()
    groups = {}
    with raw.open(newline="") as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames == FIELDS
        keys = ((*key, mode) for key in schedule() for mode in MODES)
        for key, row in zip(keys, reader, strict=True):
            seed, _, _, name, mode = key
            assert list(row.values())[:5] == list(map(str, key)) and None not in row
            reference = meta["preflight"][name]
            assert reference["a6"] == 358 and reference["a1"] == 27
            assert 0 < reference["peak_disk"] <= LIMIT
            assert row["elf_sha256"] == reference["sha256"] == fingerprints[name]
            assert int(row["elf_bytes"]) == reference["size"] > 0
            ns, rss = int(row["ns"]), int(row["rss_kib"])
            cache, allocated = int(row["cache_bytes"]), int(row["cache_allocated"])
            assert 0 <= cache <= LIMIT and 0 <= allocated <= LIMIT
            assert (cache > 0) == (name == "go") and min(ns, rss) > 0
            groups.setdefault((seed, name, mode), []).append((ns, rss, cache, allocated))
    return meta, groups


def p95(items):
    return sorted(items)[(95*len(items)-1)//100]


def report(folder):
    meta, groups = load(folder)
    print("seed tool mode n median_ms p95_ms vs_go median_kib max_kib elf_bytes cache_bytes allocated")
    for seed in (*SEEDS, "all"):
        def samples(name, mode):
            return [point for part in (SEEDS if seed == "all" else [seed])
                    for point in groups[part, name, mode]]
        for mode in MODES:
            target = median(row[0] for row in samples("go", mode))
            for name in NAMES:
                ns, rss, cache, allocated = zip(*samples(name, mode))
                print(seed, name, mode, len(ns), f"{median(ns)/1e6:.3f}",
                      f"{p95(ns)/1e6:.3f}", f"{median(ns)/target:.6f}",
                      median(rss), max(rss), meta["preflight"][name]["size"],
                      median(cache), median(allocated))
    print("seed tool median_control_over_repeat gate")
    for seed in SEEDS:
        for name in NAMES:
            pairs = zip(groups[seed, name, "repeat"], groups[seed, name, "control"], strict=True)
            ratio = median(b[0]/a[0] for a, b in pairs)
            print(seed, name, f"{ratio:.6f}", "ok" if .95 <= ratio <= 1.05 else "noise")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("folder", type=Path)
    opt.add_argument("--collect", type=Path, metavar="KITS")
    args = opt.parse_args()
    if args.collect:
        collect(args.folder.resolve(), args.collect.resolve())
    else:
        report(args.folder)
