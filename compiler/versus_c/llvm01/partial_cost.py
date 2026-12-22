"""Cross the pinned entry points and price partial analysis separately."""

import argparse
from collections import Counter
import json
from pathlib import Path
import platform
import os
from statistics import median
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from diagnostic_check import corpus, invoke, s
from startup import lay, sc
from impact.samples import examples

BASE = "e5a876428f104f1a47efa628ff4d52b356a9a80d"
NEW = "f1b1d6721745d0a991bc75f34dbfb923b8b90cf6"
PAIRS = (("base", "base"), ("base", "plain"), ("plain", "partial"))
FOCUS_BASE = "f8176dfb6e212197b310171b92210a342e9e9099"
FOCUS_NEW = "40316b2ef15bf93c08e235525e8fd818bd5b2a62"
FOCUS_PAIRS = (("base", "base"), ("base", "full"), ("full", "focus"))


def protocol(focus):
    if focus:
        return FOCUS_BASE, FOCUS_NEW, 201481, FOCUS_PAIRS
    return BASE, NEW, 201471, PAIRS


def cases():
    before, after = examples()["unknown"]
    independent = "".join(f"fn f{i}()->usize {{ return {i} }}\n" for i in range(96))
    missing = "fn leaf()->usize { return gone() }\n"

    def callers(chain):
        text = missing
        for i in range(96):
            target = f"f{i - 1}" if chain and i else "leaf"
            text += f"fn f{i}()->usize {{ return {target}() }}\n"
        return text

    return {
        "choose": (s.ROOT / "examples/v01/choose.nova").read_text(),
        "complete": before,
        "unknown": after,
        "early": missing + independent,
        "late": independent + missing,
        "chain": callers(True),
        "fan": callers(False),
    }


def audit(text, basic, partial):
    rc, out, err = basic
    status, data, message = partial
    assert (rc, err) == (status, message)
    if not data:
        assert rc and not out
        return "error"
    report = json.loads(data)
    assert report["sha256"] == sc.digest(text.encode())
    if not rc:
        assert report["status"] == "complete" and not report["unknown"]
        assert report["checked"] == json.loads(out)
        return "complete"
    assert not out and json.loads(err)["code"] == "E_UNKNOWN"
    assert report["status"] == "unknown"
    unknown = report["unknown"]
    assert unknown and unknown.keys().isdisjoint(report["checked"])
    for name in unknown:
        seen = set()
        while True:
            assert name not in seen
            seen.add(name)
            item = unknown[name]
            assert item["unknown_effects"] is True
            if item["reason"] == "missing":
                assert item["callee"] not in unknown.keys() | report["checked"].keys()
                break
            assert item["reason"] == "dependency"
            name = item["callee"]
    return "partial"


def check(tmp, trees):
    src = tmp / "input.nova"
    for mode, flags in (
        ("C11", []),
        ("IR", ["--opt-ir"]),
        ("LLVM", ["--backend", "llvm"]),
    ):
        counts = Counter()
        for name, library, text in corpus(True):
            src.write_text(text)
            opts = flags + (["--library"] if library else [])
            for diagnostic in ([], ["--diagnostics=json"]):
                options = [*opts, *diagnostic]
                old = invoke(trees["base"], src, options)
                new = invoke(trees["plain"], src, options)
                assert old == new, (mode, name, options)
                if mode == "C11":
                    more = invoke(trees["plain"], src, options + ["--partial"])
                    assert more[::2] == new[::2], name
                    if diagnostic:
                        counts[audit(text, new, more)] += 1
                elif diagnostic:
                    counts["error" if old[0] else "complete"] += 1
        print(mode, dict(counts), flush=True)


def schedule(repeat, focus=False):
    _, _, seed, pairs = protocol(focus)
    return lay.schedule(cases(), pairs, ["warm"], 48, seed + repeat)


def check_one(name, full, point):
    import partial01

    assert point[::2] == full[::2]
    if not full[1]:
        assert full[0] and not point[1]
        return "error"
    expected = partial01.focus(json.loads(full[1]), name)
    if expected is None:
        assert full[0] and not point[1]
        return "absent"
    assert json.loads(point[1]) == expected
    return "unknown" if expected["unknown"] else "checked"


def check_focus(tmp, trees):
    src = tmp / "input.nova"
    counts = Counter()
    for name, library, text in corpus(True):
        src.write_text(text)
        flags = ["--library"] if library else []
        for extra in ([], ["--partial"]):
            opts = flags + extra + ["--diagnostics=json"]
            old = invoke(trees["base"], src, opts)
            full = invoke(trees["full"], src, opts)
            assert old == full, (name, opts)
            if extra:
                data = json.loads(full[1]) if full[1] else {}
                names = sorted(
                    data.get("checked", {}).keys() | data.get("unknown", {}).keys()
                )
                if full[0] == 0 and not names:
                    counts["empty"] += 1
                    continue
                target = names[-1] if names else "absent"
                point = invoke(trees["full"], src, opts + ["--focus", target])
                counts[check_one(target, full, point)] += 1
    print("focus", dict(counts))


def generate(tmp, root, args):
    base, new, seed, pairs = protocol(args.focus)
    _, ordinary, extra = [b for _, b in pairs]
    versions = {"base": s.files(base), ordinary: s.files(new)}
    dirs = s.install(tmp, versions)
    trees = {m: dirs[m, "warm"] for m in versions}
    if args.corpus:
        return check_focus(tmp, trees) if args.focus else check(tmp, trees)
    trees[extra] = trees[ordinary]
    env = dict(os.environ, PATH="", PYTHONHASHSEED="0")
    env.pop("PYTHONPATH", None)
    inputs = cases()
    src = tmp / "input.nova"

    targets = {}
    if args.focus:
        from compiler01 import Compiler

        targets = {k: next(reversed(Compiler(text).fns)) for k, text in inputs.items()}

    def run(name, mode):
        src.write_text(inputs[name])
        flags = ["--library", "--inspect", "--diagnostics=json"]
        if args.focus or mode == "partial":
            flags.append("--partial")
        if mode == "focus":
            flags += ["--focus", targets[name]]
        cmd = [sys.executable, "-S", trees[mode] / "nova01.py", src.name, *flags]
        start = sc.now()
        p = sp.run(cmd, cwd=tmp, capture_output=True, env=env, timeout=30)
        elapsed = sc.now() - start
        assert p.returncode in (0, 1) and b"Traceback" not in p.stderr
        return (p.returncode, p.stdout, p.stderr), elapsed

    refs = {}
    outputs = []
    for name, text in inputs.items():
        for mode in trees:
            reply, _ = run(name, mode)
            refs[name, mode] = reply
            rc, out, err = reply
            outputs.append(
                dict(
                    case=name,
                    mode=mode,
                    source=sc.digest(text.encode()),
                    status=rc,
                    stdout=sc.digest(out),
                    stderr=sc.digest(err),
                    size=len(out),
                )
            )
        assert refs[name, "base"] == refs[name, ordinary]
        if args.focus:
            assert check_one(
                targets[name], refs[name, ordinary], refs[name, extra]
            ) in ("checked", "unknown")
            continue
        status = audit(text, refs[name, "plain"], refs[name, "partial"])
        assert status == ("complete" if name in ("choose", "complete") else "partial")
        if name in ("chain", "fan", "early", "late"):
            data = json.loads(refs[name, "partial"][1])
            assert len(data["checked"]) == (96 if name in ("early", "late") else 0)
    metadata = dict(
        cpu=0,
        base=base,
        new=new,
        trees=s.fingerprints(versions),
        python=platform.python_version(),
        machine=next(
            x.split(":", 1)[1].strip()
            for x in Path("/proc/cpuinfo").read_text().splitlines()
            if x.startswith("model name")
        ),
        platform=platform.platform(),
        seed=seed + args.repeat,
    )
    if args.focus:
        metadata["targets"] = targets
    if args.match:
        meta = json.loads((root / "env.json").read_text())
        assert all(meta[k] == metadata[k] for k in ("trees", "base", "new", "seed"))
        assert sc.read(root / "outputs.csv") == [
            {k: str(v) for k, v in r.items()} for r in outputs
        ]
        if args.focus:
            assert meta["targets"] == targets
        print("matched", len(outputs))
        return
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    (root / "env.json").write_text(json.dumps(metadata, indent=2) + "\n")
    sc.write(root / "outputs.csv", outputs)
    samples = []
    for r in schedule(args.repeat, args.focus):
        if not r["position"]:
            print("round", r["round"] + 1, flush=True)
        for side in "ba" if r["flip"] else "ab":
            key = r["case"], r[side]
            reply, r[side + "_ns"] = run(*key)
            assert reply == refs[key]
        samples.append(r)
    sc.write(root / "times.csv", samples)


def replay(root, repeat, focus=False):
    base, new, seed, pairs = protocol(focus)
    inputs = cases()
    meta = json.loads((root / "env.json").read_text())
    assert (meta["cpu"], meta["base"], meta["new"], meta["seed"]) == (
        0,
        base,
        new,
        seed + repeat,
    )
    keys = [(k, m) for k in inputs for _, m in pairs]
    sizes = {}
    for (name, mode), r in zip(keys, sc.read(root / "outputs.csv"), strict=True):
        assert (r["case"], r["mode"], r["source"]) == (
            name,
            mode,
            sc.digest(inputs[name].encode()),
        )
        assert int(r["status"]) == int(name not in ("choose", "complete"))
        sizes[name, mode] = int(r["size"])
    groups = {}
    for plan, r in zip(
        schedule(repeat, focus), sc.read(root / "times.csv"), strict=True
    ):
        assert all(r[k] == str(v) for k, v in plan.items())
        a, b = int(r["a_ns"]), int(r["b_ns"])
        assert min(a, b) > 0
        key = ("warm", plan["a"], plan["b"], plan["case"])
        groups.setdefault(key, []).append((a, b, plan["flip"]))
    s.report(groups)
    plain = []
    noise = False
    extra = []
    for (_, a, b, name), rows in sorted(groups.items()):
        score = median(y / x for x, y, _ in rows)
        if a == b:
            noise |= abs(score - 1) > 0.05
        elif b == pairs[1][1]:
            plain.append(score)
        else:
            extra.append(score)
            print(
                "added",
                name,
                round(median(y - x for x, y, _ in rows) / 1e6, 3),
                sizes[name, a],
                sizes[name, b],
            )
    print(
        "median",
        median(plain),
        "max",
        max(plain),
        "noise",
        noise,
        "passed",
        median(plain) <= 1.05
        and max(plain) <= 1.10
        and not noise
        and (not focus or (median(extra) <= 1.05 and max(extra) <= 1.10)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", action="store_true")
    parser.add_argument(
        "--focus", action="store_true", help="compare full and focused T18 reports"
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--new", type=Path)
    actions.add_argument("--match", action="store_true")
    actions.add_argument("--corpus", action="store_true")
    args = parser.parse_args()
    if not __debug__ or args.new and args.new.exists():
        parser.error("keep assertions, use a fresh path")
    stem = "focus_cost" if args.focus else "partial_cost"
    target = args.new or sc.HERE / (stem + ("_repeat" if args.repeat else ""))
    if args.match or args.corpus or args.new:
        with TemporaryDirectory() as work:
            generate(Path(work), target, args)
    if not args.corpus:
        replay(target, args.repeat, args.focus)
