"""Keep each binary fixed. Test a stable partition of zeros against an exact replay."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from versus_c.bits.assembly import audit
from versus_c.bits.build import HERE, build, digest, invoke
from versus_c.bits.data import DATA_SEED, ROUNDS, SHAPES, files, inputs, plan
from versus_c.bits.kernels import OPS, source
from versus_c.bits.measure import edge_checks, metadata, validate
from versus_c.calls.measure import read, write
from versus_c.goose.series import summarize

SEED = 191220
MODES = ("c", "cpp", "rust", "go", "goose", "auto")
COUNTS = [k for k, n in OPS.items() if n == 1]
CASES = {str(seed): SHAPES["sparse"] for seed in (DATA_SEED, 191219)}


def fixtures(folder=None):
    rows = []
    for label in CASES:
        (_, xs, ks), = [r for r in inputs(int(label)) if r[0] == "sparse"]
        assert xs.count(0) == len(xs)//2
        order = sorted(range(len(xs)), key=lambda i: xs[i] != 0)
        grouped = [xs[i] for i in order]
        assert grouped[:len(xs)//2] == [0]*(len(xs)//2)
        assert grouped[len(xs)//2:] == [x for x in xs if x]
        for kind, a, b in (("shuffle", xs, ks), ("group", grouped, [ks[i] for i in order])):
            rows.extend(files(label+kind, a, b, folder))
    return rows


def schedule():
    cells = [(op, mode, kind) for op in COUNTS for mode in MODES for kind in ("shuffle", "group")]
    return plan(cells, ROUNDS, SEED, shapes=CASES)


def bench(root, tmp):
    if root.exists():
        raise FileExistsError(root)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    env = metadata(cpu, ROUNDS, SEED)
    env["reps"] = CASES
    builds = [build(tmp/m, m) for m in MODES]
    print("edges", edge_checks(tmp, MODES), flush=True)
    data = fixtures(tmp)
    results = []
    for row in schedule():
        layout, flip = row["shape"], row["flip"]
        if row["position"] == 0:
            print(row["round"]+1, file=sys.stderr, flush=True)
        app = tmp/row["a"]/"app"
        ns, peaks = [0, 0], [0, 0]
        for side in (flip, 1-flip):
            order = row["b"] if side else "shuffle"
            f = tmp/(layout+order+"_"+row["op"])
            ns[side], peaks[side] = invoke(app, list(OPS).index(row["op"]), *CASES[layout], f)
        results.append(dict(row, ns_a=ns[0], ns_b=ns[1], peak_a=peaks[0], peak_b=peaks[1]))
    root.mkdir()
    write(root/"builds.csv", builds)
    write(root/"inputs.csv", data)
    write(root/"symbols.csv", audit(tmp, builds))
    write(root/"timing.csv", results)
    (root/"env.json").write_text(json.dumps(env, indent=2)+"\n")


def report(root):
    builds = read(root/"builds.csv")
    symbols = read(root/"symbols.csv")
    for mode, build_row in zip(MODES, builds, strict=True):
        assert build_row["mode"] == mode and build_row["driver"] == digest(HERE/"driver.c")
        assert build_row["source"] == sha256(source(mode).encode()).hexdigest()
        assert {s["binary"] for s in symbols if s["mode"] == mode} == {build_row["binary"]}
    results = validate(root, schedule(), ROUNDS, SEED, shapes=CASES, fixtures=fixtures)
    print("op mode order_B seed medians_ms paired_percent [Q1,Q3] wins AB BA halves")
    for key, rows in sorted(results.items()):
        print(*key, summarize([(x/reps/1e6, y/reps/1e6, flip) for x,y,flip,_,_,reps in rows]))
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.run:
        with tempfile.TemporaryDirectory() as tmp:
            bench(args.run, Path(tmp))
    report(args.run or HERE/"order")
