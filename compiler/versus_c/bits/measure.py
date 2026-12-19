"""Read the archive, run a preflight or collect paired times in a new directory."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.bits.assembly import audit
from versus_c.bits.build import GO, HERE, RUST, build, digest, invoke
from versus_c.bits.data import DATA_SEED, EDGES, MAX, ROUNDS, SEED, SHAPES, files, make_inputs, plan
from versus_c.bits.kernels import MODES, OPS, generated, source, tasks
from versus_c.calls.measure import environment, read, write
from versus_c.goose.series import summarize


def metadata(cpu, rounds, seed, *, tools=True):
    if not tools:
        import platform
        env = dict(cpu=cpu, os=platform.platform(), python=platform.python_version(), versions={
            t:sp.check_output([t, "--version"], text=True).splitlines()[0] for t in ("cc", "clang")})
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith(("model name", "flags")):
                k, v = line.split(":", 1)
                env.setdefault(k.strip().replace("flags", "features"), v.strip())
        env.update(seed=seed, data_seed=DATA_SEED, rounds=rounds, reps=SHAPES)
        return env
    env = environment(cpu)
    env.update(seed=seed, data_seed=DATA_SEED, rounds=rounds, reps=SHAPES,
               rust=RUST, go=GO, gomaxprocs=os.environ.get("GOMAXPROCS"))
    env["versions"]["go"] = sp.check_output(["go", "version"], text=True).strip()
    env["goamd64"] = sp.check_output(["go", "env", "GOAMD64"], text=True).strip()
    return env


def edge_checks(tmp, modes, task_list=tasks):
    checks = 0
    for n in (0, 1, 2, 7, 8, 9, 15, 16, 17, 63, 64, 65, 129):
        xs = (EDGES*19)[:n]
        ks = ([MAX,0,1,63,64,65,120]*19)[:n]
        name = f"edge{n}"
        list(files(name, xs, ks, tmp))
        for mode in modes:
            for op in task_list(mode):
                invoke(tmp/mode/"app", list(OPS).index(op), n, 2, tmp/(name+"_"+op))
                checks += 1
    return checks


def pair(tmp, row, slots=None):
    ns, peaks = [0, 0], [0, 0]
    op, layout, flip = row["op"], row["shape"], row["flip"]
    slot = list(OPS).index(op) if slots is None else slots[op]
    for side in (flip, 1-flip):
        mode = row[("a", "b")[side]]
        ns[side], peaks[side] = invoke(tmp/mode/"app", slot,
                                      *SHAPES[layout], tmp/(layout+"_"+op))
    return dict(**row, ns_a=ns[0], ns_b=ns[1], peak_a=peaks[0], peak_b=peaks[1])


def collect(root, tmp, schedule, rounds, env, *, slots=None):
    data = []
    for row in schedule:
        if row["position"] == 0:
            print("round", row["round"]+1, "/", rounds, file=sys.stderr, flush=True)
        data.append(pair(tmp, row, slots))
    root.mkdir()
    write(root/"timing.csv", data)
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def bench(root, tmp, sanitize=False):
    if root and root.exists():
        raise FileExistsError(root)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    modes = [m for m in MODES if not (sanitize and m in ("go", "rust"))]
    builds = [build(tmp/m, m, sanitize) for m in modes]
    edges = edge_checks(tmp, modes)
    inputs = make_inputs(tmp)
    runs = 0
    for r in inputs:
        for mode in modes:
            if r["op"] in tasks(mode):
                invoke(tmp/mode/"app", list(OPS).index(r["op"]), r["n"], 2,
                       tmp/(r["name"]+"_"+r["op"]))
                runs += 1
    print(modes, "edges", edges, "full", runs, flush=True)
    if root:
        collect(root, tmp, plan(), ROUNDS, metadata(cpu, ROUNDS, SEED))
        write(root/"builds.csv", builds)
        write(root/"inputs.csv", inputs)
        write(root/"symbols.csv", audit(tmp, builds))


def validate(root, schedule, rounds, seed, *, shapes=SHAPES, fixtures=make_inputs):
    env = json.loads((root/"env.json").read_text())
    assert (env["seed"], env["data_seed"], env["rounds"]) == (seed, DATA_SEED, rounds)
    assert env["reps"] == {k:list(v) for k,v in shapes.items()}
    assert read(root/"inputs.csv") == [{k:str(v) for k,v in r.items()} for r in fixtures()]
    results = {}
    for row, actual in zip(schedule, read(root/"timing.csv"), strict=True):
        assert all(actual[k] == str(v) for k,v in row.items())
        key = tuple(actual[k] for k in ("op", "a", "b", "shape"))
        x, y, p, q = (int(actual[k]) for k in ("ns_a", "ns_b", "peak_a", "peak_b"))
        assert min(x, y, p, q) > 0
        reps = shapes[key[3]][1]
        results.setdefault(key, []).append((x, y, row["flip"], p, q, reps))
    for k, rows in results.items():
        assert len(rows) == rounds and sum(r[2] for r in rows) == rounds//2
    return results


def statistics(rows):
    ratios = [y/x for x,y,*_ in rows]
    sides = [median(y/x for x,y,f,*_ in rows if f == i) for i in (0,1)]
    return median(ratios), (min(sides) <= 1.10 < max(sides))


def print_summary(results):
    print("op A B shape medians_ms paired_percent [Q1,Q3] wins AB BA halves peak_B_KiB order_crosses_110")
    for key, rows in sorted(results.items()):
        stats = summarize([(x/reps/1e6, y/reps/1e6, flip) for x,y,flip,_,_,reps in rows])
        print(*key, stats, max(row[4] for row in rows), int(statistics(rows)[1]))


def report(root):
    builds = read(root/"builds.csv")
    assert [r["mode"] for r in builds] == list(MODES)
    for r in builds:
        assert r["driver"] == digest(HERE/"driver.c")
        assert r["source"] == sha256(source(r["mode"]).encode()).hexdigest()
        assert int(r["ns"]) > 0 and int(r["size"]) > 0
        if r["mode"] in ("auto", "portable", "plain"):
            code = generated(r["mode"], source(r["mode"]))
            assert r["lowered"] == sha256(code.encode()).hexdigest()
    symbols = read(root/"symbols.csv")
    assert len({(s["mode"],s["symbol"]) for s in symbols}) == len(symbols)
    for r in builds:
        entries = [s for s in symbols if s["mode"] == r["mode"]]
        assert all(s["binary"] == r["binary"] and int(s["size"]) > 0 for s in entries)
        assert set(tasks(r["mode"])) == {s["op"] for s in entries if s["symbol"] == "map_"+s["op"]}
    results = validate(root, plan(), ROUNDS, SEED)
    print_summary(results)
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    a = p.add_mutually_exclusive_group()
    a.add_argument("--run", type=Path)
    a.add_argument("--check", action="store_true")
    a.add_argument("--sanitize", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.run or args.check or args.sanitize:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args.run, Path(tmp), args.sanitize)
    if not (args.sanitize or args.check):
        report(args.run or HERE/"native")
