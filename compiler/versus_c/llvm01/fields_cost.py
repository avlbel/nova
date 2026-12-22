"""Time the optional object profile and compare outputs with the measured kernels."""

import argparse
import json
import os
from pathlib import Path
import platform
from statistics import median
from tempfile import TemporaryDirectory

from fields_cli import BASE, NEW, TASKS, PAIRS, Driver, cases, s, sc


def seed(version, repeat):
    return 201477 + int(version == 19) + 2 * repeat


def schedule(version, repeat):
    return s.lay.schedule(TASKS, PAIRS, ["warm"], 48, seed(version, repeat))


def verify(version, outputs):
    text = cases()
    assert len(outputs) == 18
    refs = {
        (r["module"], r["mode"]): r["obj"]
        for r in sc.read(sc.HERE / f"isolate_cost{version}/builds.csv")
    }
    for name in TASKS:
        standard = outputs[name, "base"]
        explicit = outputs[name, "neighbor"]
        assert outputs[name, "plain"] == standard
        assert (standard != explicit) == (version == 19 and name in TASKS[:4])
        if (name, "llvm") in refs:
            assert standard == refs[name, "llvm"] and explicit == refs[name, "solo"]
        if version == 19 and name in TASKS[:4]:
            folder = {"adjacent": "wide_solo19", "rise": "wide_rise19"}.get(
                name, f"fields_{name}19"
            )
            rows = sc.read(sc.HERE / folder / "builds.csv")
            for base, want in (("llvm", standard), ("solo", explicit)):
                assert {(r["source"], r["obj"]) for r in rows if r["base"] == base} == {
                    (sc.digest(text[name].encode()), want)
                }


def generate(tmp, version, repeat, root, match):
    d = Driver(tmp, version)
    inputs = cases()
    builds = []
    refs = {}
    for name, text in inputs.items():
        for mode in d.roots:
            rc, err, digest = d.invoke(text, mode)[0]
            assert not rc and not err
            refs[name, mode] = digest
            builds.append(
                dict(case=name, mode=mode, source=sc.digest(text.encode()), obj=digest)
            )
    verify(version, refs)
    env = dict(
        base=BASE,
        new=NEW,
        trees=d.trees,
        library=sc.digest(d.lib.read_bytes()),
        version=version,
        cpu=0,
        seed=seed(version, repeat),
        platform=platform.platform(),
        python=platform.python_version(),
        machine=next(
            x.split(":", 1)[1].strip()
            for x in Path("/proc/cpuinfo").read_text().splitlines()
            if x.startswith("model name")
        ),
    )
    if match:
        meta = json.loads((root / "env.json").read_text())
        assert all(
            meta[k] == env[k]
            for k in ("library", "trees", "new", "base", "version", "seed")
        )
        assert builds == sc.read(root / "builds.csv")
        print("matched", len(builds))
        return
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    sc.write(root / "builds.csv", builds)
    samples = []
    for r in schedule(version, repeat):
        if not r["position"]:
            print("round", r["round"] + 1, flush=True)
        for side in "ba" if r["flip"] else "ab":
            name, mode = r["case"], r[side]
            (rc, err, digest), r[side + "_ns"] = d.invoke(inputs[name], mode)
            assert not rc and not err and digest == refs[name, mode]
        samples.append(r)
    sc.write(root / "times.csv", samples)


def replay(version, repeat, root):
    env = json.loads((root / "env.json").read_text())
    assert (env["base"], env["new"], env["version"], env["seed"], env["cpu"]) == (
        BASE,
        NEW,
        version,
        seed(version, repeat),
        0,
    )
    sources = cases()
    outputs = {}
    for r in sc.read(root / "builds.csv"):
        key = r["case"], r["mode"]
        assert sc.digest(sources[key[0]].encode()) == r["source"] and key not in outputs
        outputs[key] = r["obj"]
    verify(version, outputs)
    groups = {}
    for plan, r in zip(
        schedule(version, repeat), sc.read(root / "times.csv"), strict=True
    ):
        assert all(r[k] == str(v) for k, v in plan.items())
        x, y = int(r["a_ns"]), int(r["b_ns"])
        assert min(x, y) > 0
        key = ("warm", plan["a"], plan["b"], plan["case"])
        groups.setdefault(key, []).append((x, y, plan["flip"]))
    s.report(groups)
    passed = True
    for a, b in PAIRS:
        ratios = [median(y / x for x, y, _ in groups["warm", a, b, k]) for k in TASKS]
        ok = (
            max(abs(x - 1) for x in ratios) <= 0.05
            if a == b
            else median(ratios) <= 1.05 and max(ratios) <= 1.10
        )
        print(a, b, median(ratios), max(ratios), ok)
        passed &= ok
    print("passed", passed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, type=int, choices=(17, 19))
    parser.add_argument("--repeat", action="store_true")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--match", action="store_true")
    options.add_argument("--new", type=Path)
    p = parser.parse_args()
    if not __debug__ or p.new and p.new.exists():
        parser.error("keep assertions, use a fresh path")
    suffix = "_repeat" if p.repeat else ""
    root = p.new or sc.HERE / f"fields_cost{p.version}{suffix}"
    if p.match or p.new:
        with TemporaryDirectory() as work:
            generate(Path(work), p.version, p.repeat, root, p.match)
    replay(p.version, p.repeat, root)
