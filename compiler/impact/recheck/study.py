"""Full vs dependency-directed second pass for explicit finite scalar checks."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import subprocess as sp
from time import perf_counter_ns

if __package__:
    from .review import Cost, evaluate
else:
    from review import Cost, evaluate
from impact.batch.review import encoded
from impact.compare import compare, snapshot
from versus_c.calls.measure import read, write

ROOT = Path(__file__).resolve().parent
SIZES = (2048, 8192)
EDITED = (0, 1, 3, 12)
ROUNDS = 24


def pair(size, edits, shift=False):
    def module(change):
        parts = []
        for i in range(12):
            delta = 9 if change and i < edits else 8
            parts.extend([
                f"fn fee{i}(x:usize)->usize {{ if x == {i+1} {{ return {delta} }}\nreturn x % 53 }}",
                f"fn net{i}(x:usize)->usize {{ return fee{i}(x) * 2 }}",
                f"fn quote{i}(x:usize)->usize {{ return net{i}(x) + 1 }}",
            ])
        return ("\n".join(parts)+"\n").encode()

    checks = [dict(entry=f"quote{i}", lo=0, hi=size - 1) for i in range(12)]
    return [module(False), (b"\n" if shift else b"") + module(True)], {"checks": checks}


def digest(values):
    data = json.dumps(list(map(encoded, values)), separators=(",", ":")).encode()
    return sha256(data).hexdigest()


def verify(raw, request, shift=False):
    full, selected = {}, {}
    a, left = evaluate(raw, request, run=True, full=True, observations=full)
    b, right = evaluate(raw, request, run=True, observations=selected)
    assert a == b and a < 2, (left, right)
    assert full == selected and left["checks"] == right["checks"], (left, right)
    if shift:
        side = {}
        c, moved = evaluate(raw, request, run=True, reuse_values=True, observations=side)
        assert a == c and full == side and left["checks"] == moved["checks"]
        return moved, side
    return right, selected


def panels(shift=False):
    rows = []
    for group in ("a", "b"):
        cases = json.loads((ROOT / f"edges_{group}.json").read_text())
        assert len(cases) == 5
        for case in cases:
            raw = [case[k].encode() for k in ("before", "after")]
            jobs = [dict(entry=k, lo=0, hi=15) for k in ("left", "right")]
            result, actual = verify(raw, {"checks": jobs}, shift)
            changed = sorted(k for k, (old, new) in actual.items() if old != new)
            assert changed == sorted(case["changed"]), (case["name"], changed)
            prior = compare(*(snapshot(s.decode()) for s in raw))["review"]
            for item in result["checks"]:
                name = item["entry"]
                old, new = actual[name]
                info = result["plan"]["entries"][name]
                rows.append(dict(case=case["name"], entry=name, changed=int(name in changed),
                                 structural=int(name in prior), repeated=int(name not in result["reused"]),
                                 reason=info["reason"], path=" ".join(info.get("path", [])),
                                 before=digest(old), after=digest(new),
                                 sample=json.dumps(item["examples"][:1], separators=(",", ":"))))
    return rows


def expected(size, edits, shift=False):
    raw, spec = pair(size, edits, shift)
    result, values = verify(raw, spec, shift)
    assert len(result["reused"]) == 12 - edits
    for i, job in enumerate(spec["checks"]):
        old = [2 * (8 if x == i+1 else x % 53) + 1 for x in range(size)]
        new = old.copy()
        if i < edits:
            new[i+1] = 19
        assert values[job["entry"]] == (old, new)
    return result


def schedule(seed):
    rng = Random(seed)
    keys = [(s, e, f) for s in SIZES for e in EDITED for f in ("full", "reuse")]
    flips = {}
    for key in keys:
        v = [0, 1] * (ROUNDS // 2)
        rng.shuffle(v)
        flips[key] = v
    for r in range(ROUNDS):
        rng.shuffle(keys)
        for pos, key in enumerate(keys):
            size, edits, mode = key
            yield dict(round=r, position=pos, size=size, edits=edits, mode=mode, flip=flips[key][r])


def run(root, seed, shift):
    if os.getenv("LANE_SANITIZE"):
        raise ValueError("use --verify for sanitizers")
    os.sched_setaffinity(0, {0})
    root.mkdir()
    env = dict(cpu=0, platform=platform.platform(), python=platform.python_version(), seed=seed,
               cc=sp.check_output(["cc", "--version"], text=True).splitlines()[0],
               flags=["-std=c11", "-O2"], rounds=ROUNDS)
    env["shift"] = shift
    (root / "env.json").write_text(json.dumps(env, indent=2)+"\n")
    reports = {(s, e): expected(s, e, shift) for s in SIZES for e in EDITED}
    (root / "reports.json").write_text(json.dumps(list(reports.values()), indent=2)+"\n")
    rows = []
    for conf in schedule(seed):
        if not conf["position"]:
            print("round", conf["round"] + 1, flush=True)
        s, e = conf["size"], conf["edits"]
        raw, req = pair(s, e, shift)
        reference = reports[s, e]
        row = dict(conf)
        for i in (conf["flip"], 1 - conf["flip"]):
            full = i == 0 or conf["mode"] == "full"
            cost = Cost()
            start = perf_counter_ns()
            code, result = evaluate(raw, req, run=True, full=full and not shift,
                                    reuse_values=shift and not full, cost=cost)
            elapsed = perf_counter_ns() - start
            assert code == int(e > 0) and result["checks"] == reference["checks"]
            if shift and full:
                assert all(v["action"] == "repeat" for v in result["plan"]["entries"].values())
            else:
                assert result["plan"] == reference["plan"]
            assert result["reused"] == ([] if full else reference["reused"])
            for field, value in (("ns", elapsed), ("compile", cost.compile_ns),
                                 ("builds", cost.builds), ("launches", cost.launches)):
                row[field + "ab"[i]] = value
        rows.append(row)
    write(root / "timing.csv", rows)


def replay(root, seed, shift):
    env = json.loads((root / "env.json").read_text())
    assert (env["seed"], env["rounds"]) == (seed, ROUNDS)
    assert env.get("shift", False) == shift
    reports = json.loads((root / "reports.json").read_text())
    for (s, e), r in zip(((s, e) for s in SIZES for e in EDITED), reports, strict=True):
        raw, req = pair(s, e, shift)
        assert r["sha256"] == [sha256(b).hexdigest() for b in raw]
        ticket = evaluate(raw, req, reuse_values=shift)[1]
        assert all(r["plan"][k] == ticket[k] for k in ("edits", "entries"))
        assert r["status"] == ("violation" if e else "matches-on-domain")
        assert r["reused"] == [f"quote{i}" for i in range(e, 12)]
        assert (r["builds"], r["launches"]) == (1 + int(e > 0), 12+e)
        for i, job in enumerate(r["checks"]):
            examples = [dict(x=str(i+1), before="17", after="19")] if i < e else []
            assert job == dict(entry=f"quote{i}", lo="0", hi=str(s-1), examples=examples,
                               status="violation" if i < e else "matches-on-domain",
                               other_count=int(i < e))
        assert len(r["checks"]) == 12
    groups = {}
    for row, conf in zip(read(root / "timing.csv"), schedule(seed), strict=True):
        assert all(row[k] == str(v) for k, v in conf.items())
        e = conf["edits"]
        for side in "ab":
            full = side == "a" or conf["mode"] == "full"
            assert int(row["builds"+side]) == (2 if full or e else 1)
            assert int(row["launches"+side]) == (24 if full else 12+e)
            assert 0 < int(row["compile"+side]) <= int(row["ns"+side])
        key = conf["size"], e, conf["mode"]
        groups.setdefault(key, []).append((int(row["nsa"]), int(row["nsb"])))
    print("size edits b full_ms b_ms median_b/full")
    for key, pairs in sorted(groups.items()):
        print(*key, *(f"{median(col)/1e6:.2f}" for col in zip(*pairs)),
              f"{median(b/a for a, b in pairs):.4f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--second", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--example", type=Path)
    parser.add_argument("--shift", action="store_true")
    parser.add_argument("--clang", action="store_true", help="read the alternate compiler series")
    args = parser.parse_args()
    if not __debug__ or sum((args.new is not None, args.verify, args.example is not None)) > 1:
        parser.error("keep assertions and select one operation")
    if args.clang and (args.shift or args.example or args.verify):
        parser.error("--clang refers to the unshifted timing series")
    if args.example:
        args.example.mkdir()
        sources, request = pair(2048, 1, args.shift)
        for name, data in zip(("before", "after"), sources):
            (args.example / (name+".nova")).write_bytes(data)
        (args.example / "request.json").write_text(json.dumps(request, indent=2)+"\n")
    elif args.verify:
        assert [{k: str(v) for k,v in row.items()} for row in panels(args.shift)] == read(ROOT / ("moved.csv" if args.shift else "panels.csv"))
        for size in SIZES:
            for edits in EDITED:
                expected(size, edits, args.shift)
        if args.shift:
            from impact.batch.study import bundle
            from impact.batch.review import inspect
            for narrow in (True, False):
                raw, spec = bundle(narrow=narrow)
                result, _ = verify(raw, {"checks": spec["checks"]}, True)
                _, old = inspect(raw, spec, run=True, chains=True, reuse=True)
                assert result["checks"] == old["checks"]
                print("batch", narrow, "matched", len(old["checks"]))
        print("verified independent examples and generated programs")
    else:
        seed = 201690 + args.second + 2 * args.shift
        name = "repeat" if args.second else "first"
        prefix = "clang_" if args.clang else "shift_" if args.shift else ""
        root = args.new or ROOT / (prefix + name)
        if args.new:
            if args.clang and "clang" not in sp.check_output(["cc", "--version"], text=True).splitlines()[0]:
                parser.error("--clang expects cc to invoke Clang")
            run(root, seed, args.shift)
        if args.clang:
            assert "clang" in json.loads((root / "env.json").read_text())["cc"]
            assert (root / "reports.json").read_bytes() == (ROOT / name / "reports.json").read_bytes()
        replay(root, seed, args.shift)
