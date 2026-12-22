"""CLI startup with isolated project bytecode caches and exact output checks."""

import argparse
from collections import defaultdict
import io
import json
import os
from pathlib import Path
import platform
from statistics import median, quantiles
import subprocess as sp
import sys
import tarfile
import tempfile

import stage_cost as sc
import startup_layout as lay

ROOT = sc.HERE.parents[1]
EX = ROOT / "examples/v01"
MODES, PAIRS, CACHES, SEED, ROUNDS = (
    lay.MODES,
    lay.PAIRS,
    lay.CACHES,
    lay.SEED,
    lay.ROUNDS,
)
TASKS = ("check", "inspect", "ir", "llvm", "object")
BAD = b"fn main() -> i32 { return true }\n"


def programs():
    compact = (EX / "compact.nova").read_bytes()
    library = sc.stage_cases.sources()["compact"].encode()
    return {
        "check": (compact, ["--check"], 0),
        "inspect": ((EX / "choose.nova").read_bytes(), ["--inspect", "--library"], 0),
        "ir": (compact, ["--opt-ir", "--emit-c"], 0),
        "llvm": (compact, ["--backend", "llvm", "--emit-llvm"], 0),
        "object": (
            library,
            ["--backend", "llvm", "--object", "--library", "-o", "out"],
            0,
        ),
        "help": (b"", ["--help"], 0),
        "bad": (BAD, ["--backend", "llvm", "--object", "-o", "out"], 1),
        "bad-c": (BAD, ["--emit-c", "-o", "out"], 1),
        "conflict": (compact, ["--check", "--emit-c"], 2),
        "c": (compact, ["--emit-c"], 0),
        "graph": (compact, ["--backend", "llvm", "--inspect"], 0),
    }


def files(base):
    def git(*args):
        return sp.check_output(["git", *args], cwd=ROOT.parent)

    names = (
        git("ls-tree", "-r", "--name-only", base, "--", "compiler")
        .decode()
        .splitlines()
    )
    chosen = [
        n
        for n in names
        if Path(n).parent in (Path("compiler"), Path("compiler/llvm_backend01"))
        and Path(n).suffix in (".py", ".h")
        and not Path(n).name.startswith("test_")
    ]
    assert "compiler/nova01.py" in chosen
    with tarfile.open(fileobj=io.BytesIO(git("archive", base, "--", *chosen))) as tar:
        return {
            name.removeprefix("compiler/"): tar.extractfile(name).read().decode()
            for name in chosen
        }


def install(tmp, variants):
    dirs = {}
    for m, tree in variants.items():
        for cache in CACHES:
            root = tmp / m / cache
            for name, text in tree.items():
                dest = root / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(text)
            dirs[m, cache] = root
    return dirs


def clear(root):
    for p in root.rglob("*.pyc"):
        assert p.parent.name == "__pycache__"
        p.unlink()


def invoke(tmp, root, cache, case, env):
    text, args, rc = case
    src = tmp / "input.nova"
    out = tmp / "out"
    src.write_bytes(text)
    out.write_bytes(b"keep")
    if cache == "fresh":
        clear(root)
    cmd = [
        sys.executable,
        "-BS" if cache == "disabled" else "-S",
        root / "nova01.py",
        *args,
        src.name,
    ]
    start = sc.now()
    p = sp.run(cmd, cwd=tmp, capture_output=True, env=env, timeout=60)
    ns = sc.now() - start
    assert p.returncode == rc and b"Traceback" not in p.stderr, (cmd, p.stderr)
    assert src.read_bytes() == text
    if rc:
        assert not p.stdout and p.stderr and out.read_bytes() == b"keep"
    else:
        assert not p.stderr
        assert (out.read_bytes() != b"keep") == ("-o" in args)
    assert any(root.rglob("*.pyc")) == (cache != "disabled")
    ref = dict(
        source=sc.digest(text),
        args=" ".join(args),
        status=rc,
        stdout=sc.digest(p.stdout),
        stderr=sc.digest(p.stderr),
        out=sc.digest(out.read_bytes()),
    )
    return ref, ns


def prepare(tmp, dirs, cases, modes, env):
    refs = {}
    for name, case in cases.items():
        for mode in modes:
            for cache in CACHES:
                r, _ = invoke(tmp, dirs[mode, cache], cache, case, env)
                assert refs.setdefault(name, r) == r, (name, mode, cache, r)
    print("verified", len(cases) * len(modes) * len(CACHES), flush=True)
    return refs


def fingerprints(variants):
    return {
        m: sc.digest(json.dumps(t, sort_keys=True).encode())
        for m, t in variants.items()
    }


def generate(tmp, root, versions, variants, cases, schedule, check, match):
    modes = tuple(variants)
    dirs = install(tmp, variants)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    env["PYTHONHASHSEED"] = "0"
    refs = prepare(tmp, dirs, cases, modes, env)
    if check:
        return
    rows = [dict(case=k, **v) for k, v in refs.items()]
    metadata = dict(
        cpu=0,
        python=platform.python_version(),
        platform=platform.platform(),
        machine=next(
            s.split(":", 1)[1].strip()
            for s in Path("/proc/cpuinfo").read_text().splitlines()
            if s.startswith("model name")
        ),
        trees=fingerprints(variants),
        **versions,
    )
    if match:
        assert sc.read(root / "outputs.csv") == [
            {k: str(v) for k, v in r.items()} for r in rows
        ]
        old = json.loads((root / "env.json").read_text())
        for k in ("trees", *versions):
            assert old[k] == metadata[k]
        print("matched", len(rows))
        return
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    (root / "env.json").write_text(json.dumps(metadata, indent=2) + "\n")
    sc.write(root / "outputs.csv", rows)
    samples = []
    for plan in schedule:
        if not plan["position"]:
            print("round", plan["round"] + 1, flush=True)
        name, cache = plan["case"], plan["cache"]
        row = plan.copy()
        for side in "ba" if plan["flip"] else "ab":
            result, ns = invoke(tmp, dirs[plan[side], cache], cache, cases[name], env)
            assert result == refs[name], plan
            row[side + "_ns"] = ns
        samples.append(row)
    sc.write(root / "times.csv", samples)


def replay(root, cases, schedule, *, base=lay.BASE):
    env = json.loads((root / "env.json").read_text())
    assert env["cpu"] == 0 and env["base"] == base
    for (name, (text, args, rc)), r in zip(
        cases.items(), sc.read(root / "outputs.csv"), strict=True
    ):
        assert (
            r["case"] == name and int(r["status"]) == rc and r["args"] == " ".join(args)
        )
        assert r["source"] == sc.digest(text)
        assert all(len(r[k]) == 64 for k in ("stdout", "stderr", "out"))
    data = defaultdict(list)
    for plan, r in zip(schedule, sc.read(root / "times.csv"), strict=True):
        assert all(r[k] == str(v) for k, v in plan.items())
        x, y = int(r["a_ns"]), int(r["b_ns"])
        assert min(x, y) > 0
        data[r["cache"], r["a"], r["b"], r["case"]].append((x, y, int(r["flip"])))
    return data


def report(data):
    print("pairs", sum(map(len, data.values())))
    print("cache A B task ms_A ms_B delta% Q1 Q3 AB BA halves")
    values = defaultdict(list)
    for k, g in sorted(data.items()):
        r = [100 * (y / x - 1) for x, y, _ in g]
        q1, m, q3 = quantiles(r, n=4, method="inclusive")
        split = [
            median(100 * (y / x - 1) for x, y, _ in part) for part in sc.parts(g)[1:]
        ]
        ms = [median(row[i] for row in g) / 1e6 for i in range(2)]
        print(*k, *(round(x, 3) for x in (*ms, m, q1, q3, *split)))
        values[k[:3]].append(m)
        if k[1] == k[2] and abs(m) > 5:
            print("noise", k)
    for k, v in sorted(values.items()):
        print(
            "summary",
            *k,
            len(v),
            *(round(z, 3) for z in (min(v), median(v), max(v))),
            sum(z <= -8 for z in v),
        )


def schedule():
    return lay.schedule(TASKS, PAIRS, CACHES, ROUNDS, SEED)


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path)
    parser.add_argument("--lib", type=Path)
    g = parser.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true")
    g.add_argument("--new", type=Path)
    g.add_argument("--match", action="store_true")
    a = parser.parse_args()
    if not __debug__ or a.new and (a.data or a.new.exists()):
        parser.error("fresh path, assertions on")
    return a


def main():
    a = arguments()
    root = a.new or a.data or sc.HERE / "startup_data"
    cases = programs()
    if a.check or a.new or a.match:
        lib = sc.select(19, a.lib)
        old = files(lay.BASE)
        variants = {m: lay.variant(old, m) for m in MODES}
        with tempfile.TemporaryDirectory() as work:
            versions = dict(base=lay.BASE, llvm=sc.digest(lib.read_bytes()), version=19)
            generate(
                Path(work),
                root,
                versions,
                variants,
                cases,
                schedule(),
                a.check,
                a.match,
            )
        if a.check:
            return
    report(replay(root, cases, schedule()))


if __name__ == "__main__":
    main()
