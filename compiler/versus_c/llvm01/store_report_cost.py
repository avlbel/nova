"""CLI overhead of requesting Store sizes, measured separately from ordinary use."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from diagnostic_cost import lay, s, sc
from detach_check import COMPILER, sources
from impact.samples import examples

BASE = "23a7e34a9afd84f5630415dc31c01126bd5bee93"
NEW = "b94c712acfa31e29b6431e9a39c75a5f29fcc518"
PAIRS = (("base", "base"), ("base", "plain"), ("plain", "rich"))
FLAGS = ["--library", "--inspect"]


def cases():
    index, full = examples()["layout"]
    return {
        "choose": (COMPILER / "examples/v01/choose.nova").read_bytes(),
        "index": index.encode(),
        "full": full.encode(),
        "local": (COMPILER / "queue/entity/access/bind1.nova").read_bytes(),
        "packed": (COMPILER / "generalization/cache.nova").read_bytes(),
    }


def plan(repeat):
    return lay.schedule(cases(), PAIRS, ["warm"], 48, 201457 + repeat)


def command(text, mode):
    return text, FLAGS + (["--store-layout"] if mode == "rich" else []), 0


def invoke(tree, src, flags, env):
    proc = sp.run(
        [sys.executable, "-S", tree / "nova01.py", src.name, "--inspect", *flags],
        capture_output=True,
        env=env,
        cwd=src.parent,
        timeout=60,
    )
    assert proc.returncode in (0, 1) and b"Traceback" not in proc.stderr, proc.stderr
    return proc.returncode, proc.stdout, proc.stderr


def compatibility(tmp, trees, env):
    src = tmp / "input.nova"
    for flags in ([], ["--opt-ir"]):
        counts = Counter()
        for name, library, text in sources():
            src.write_text(text)
            opts = flags + (["--library"] if library else [])
            prev = invoke(trees["base", "warm"], src, opts, env)
            plain = invoke(trees["plain", "warm"], src, opts, env)
            assert prev == plain, (name, flags)
            rich = invoke(trees["plain", "warm"], src, [*opts, "--store-layout"], env)
            if plain[0]:
                assert rich == plain, (name, flags)
                counts["error"] += 1
                continue
            assert not rich[0] and not rich[2], (name, flags, rich[2])
            data = json.loads(rich[1])
            for info in data.values():
                entries = info.pop("store_layout", [])
                declared = [
                    (x["site"], x["type"])
                    for x in info["placement"]
                    if x["type"].startswith("Store<")
                ]
                assert [(x["site"], x["type"]) for x in entries] == declared
                counts["sites"] += len(entries)
            assert data == json.loads(plain[1]), (name, flags)
            counts["ok"] += 1
        print(flags or ["C11"], dict(counts), flush=True)


def collect(tmp, root, args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["PYTHONHASHSEED"] = "0"
    versions = dict(base=s.files(BASE), plain=s.files(NEW))
    trees = s.install(tmp, versions)
    if args.corpus:
        return compatibility(tmp, trees, env)
    tools = {
        name: sp.check_output([name, "--version"], text=True).splitlines()[0]
        for name in ("cc", "nm")
    }
    metadata = dict(
        base=BASE,
        new=NEW,
        trees=s.fingerprints(versions),
        tools=tools,
        python=platform.python_version(),
        platform=platform.platform(),
        cpu=0,
        machine=next(
            x.split(":", 1)[1].strip()
            for x in Path("/proc/cpuinfo").read_text().splitlines()
            if x.startswith("model name")
        ),
    )
    variants = {
        "base": trees["base", "warm"],
        "plain": trees["plain", "warm"],
        "rich": trees["plain", "warm"],
    }
    refs = {}
    inputs = cases()
    for name, text in inputs.items():
        for mode, tree in variants.items():
            ref, _ = s.invoke(tmp, tree, "warm", command(text, mode), env)
            refs[name, mode] = ref
        assert refs[name, "base"] == refs[name, "plain"]
        assert (refs[name, "plain"]["stdout"] == refs[name, "rich"]["stdout"]) == (
            name == "choose"
        )
    rows = [dict(case=k, mode=m, **v) for (k, m), v in refs.items()]
    if args.match:
        saved = json.loads((root / "env.json").read_text())
        for field in ("base", "new", "trees", "tools"):
            assert metadata[field] == saved[field]
        assert sc.read(root / "outputs.csv") == [
            {k: str(v) for k, v in r.items()} for r in rows
        ]
        print("matched", len(rows))
        return
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    (root / "env.json").write_text(json.dumps(metadata, indent=2) + "\n")
    sc.write(root / "outputs.csv", rows)
    samples = []
    for row in plan(args.repeat):
        name = row["case"]
        if row["position"] == 0:
            print("round", row["round"] + 1, flush=True)
        for side in "ba" if row["flip"] else "ab":
            mode = row[side]
            ref, ns = s.invoke(
                tmp, variants[mode], "warm", command(inputs[name], mode), env
            )
            assert ref == refs[name, mode]
            row[side + "_ns"] = ns
        samples.append(row)
    sc.write(root / "times.csv", samples)


def replay(root, repeat):
    meta = json.loads((root / "env.json").read_text())
    assert (meta["base"], meta["new"], meta["cpu"]) == (BASE, NEW, 0)
    inputs = cases()
    keys = [(k, m) for k in inputs for m in ("base", "plain", "rich")]
    for (name, mode), r in zip(keys, sc.read(root / "outputs.csv"), strict=True):
        text, flags, rc = command(inputs[name], mode)
        assert (r["case"], r["mode"], r["args"], r["status"]) == (
            name,
            mode,
            " ".join(flags),
            str(rc),
        )
        assert r["source"] == sc.digest(text)
    groups = {}
    for expected, record in zip(plan(repeat), sc.read(root / "times.csv"), strict=True):
        assert all(record[k] == str(v) for k, v in expected.items())
        x, y = int(record["a_ns"]), int(record["b_ns"])
        assert min(x, y) > 0
        key = expected["cache"], expected["a"], expected["b"], expected["case"]
        groups.setdefault(key, []).append((x, y, expected["flip"]))
    s.report(groups)
    plain = []
    for (_, a, b, name), rows in sorted(groups.items()):
        if a == "base" and b == "plain":
            plain.append(median(y / x for x, y, _ in rows))
        if b == "rich":
            print("added ms", name, round(median(y - x for x, y, _ in rows) / 1e6, 3))
    print(
        "ordinary median and max",
        median(plain),
        max(plain),
        "passed",
        median(plain) <= 1.05 and max(plain) <= 1.1,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--repeat", action="store_true")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--new", type=Path)
    actions.add_argument("--match", action="store_true")
    actions.add_argument("--corpus", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.new and (args.data or args.new.exists())):
        parser.error("keep assertions, use fresh directories")
    root = (
        args.new
        or args.data
        or sc.HERE / ("store_cost_repeat" if args.repeat else "store_cost")
    )
    if args.new or args.match or args.corpus:
        with TemporaryDirectory() as work:
            collect(Path(work), root, args)
    if not args.corpus:
        replay(root, args.repeat)


if __name__ == "__main__":
    main()
