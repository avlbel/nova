"""Cross-check mixed edits against outcomes computed from the generating parameters."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
import subprocess as sp

from review import evaluate
from impact.audit.verify import Trap
from impact.recheck.compact import render
from study import ROOT, digest
from versus_c.calls.measure import read, write

SEED = 201699
N = 192
SAN = 24
DOMAIN = range(64)
MODES = ("identical", "position", "body", "rename", "parameters", "arguments",
         "replace", "mixed")


def make(index):
    rng = Random(SEED + index)
    mode = MODES[index % len(MODES)]
    kinds = ["zero divisor", "overflow", None, None, "overflow", "zero divisor"]
    hot = [rng.randrange(2, 64) for _ in kinds]
    hot[1] = hot[0]  # two failures at the same input
    constants = rng.sample(range(3, 32), len(hot))
    layers = [[0, 1], [2, 3]] + [rng.choices(range(len(hot)), k=2) for _ in range(3)]
    choice = rng.randrange(2, 5)
    tab = " " * rng.randrange(1, 7)
    moved = rng.randrange(1, 4)
    require = (index//8) % 3
    jobs = [dict(entry=f"out{i}", lo=0, hi=63) for i in range(6)]
    if require:
        jobs[-1]["change"] = [1, 1, 2]

    def version(after):
        def changed(what):
            return after and mode in (what, "mixed")

        shift = changed("position")
        names = [f"leaf{i}" for i in range(len(hot))]
        if changed("rename"):
            names[2] = "other"
        lines = ["// moved } fn"] * moved if shift else []
        faults, amounts = {}, list(constants)
        if changed("body"):
            amounts[2] += 1
        for i, name in enumerate(names):
            prefix = f"fn {name}(x:usize)->usize {{ if x == {hot[i]} {{ return "
            if shift and i % 2 == 0:
                prefix += tab
            if kinds[i]:
                faults[i] = Trap(kinds[i], f"{len(lines)+1}:{len(prefix)+1}")
                if kinds[i] == "overflow":
                    value = "0 - (x + 1)"
                else:
                    value = f"{amounts[i]} / (x - {hot[i]})"
            else:
                value = str(amounts[i])
            lines.extend([prefix+value+" }", f"return x % {i+3} }}"])
        swapped = changed("parameters")
        args = "b:usize,a:usize" if swapped else "a:usize,b:usize"
        lines.append(f"fn pair({args})->usize {{ return a + b * 2 }}")
        outputs = {}
        for j, (a, b) in enumerate(layers):
            if changed("arguments") and j in (0, choice):
                a, b = b, a
            if changed("replace") and j == 1:
                a, b = 4, 5
            name = f"out{j}"
            lines.append(f"fn {name}(x:usize)->usize {{ return pair({names[a]}(x), {names[b]}(x)) }}")
            # Nova evaluates arguments left-to-right even with reversed formal names.
            values = []
            for x in DOMAIN:
                first = next((faults[k] for k in (a, b) if k in faults and x == hot[k]), None)
                if first is not None:
                    values.append(first)
                else:
                    u, v = [amounts[k] if x == hot[k] else x % (k+3) for k in (a, b)]
                    values.append(2*u + v if swapped else u + 2*v)
            outputs[name] = values
        transition = after and require == 2 and mode not in ("identical", "position")
        body = "if x == 1 { return 2 }\n" if transition else ""
        lines.append("fn out5(x:usize)->usize { "+body+"return x % 9 }")
        outputs["out5"] = [2 if x == 1 and transition else x % 9 for x in DOMAIN]
        end = "\r\n" if shift else "\n"
        return end.join(lines).encode(), outputs

    old, before = version(False)
    new, after = version(True)
    expected = {k: (before[k], after[k]) for k in before}
    return mode, [old, new], dict(checks=jobs), expected


def fixture(index):
    mode, raw, request, expected = make(index)
    deltas = {k: sum(x != y for x,y in zip(*v, strict=True)) for k,v in expected.items()}
    keys = [k for k in deltas if deltas[k] and k != "out5"]
    required = "change" in request["checks"][-1]
    if required and not deltas["out5"]:
        keys.append("out5")
    hashes = [digest(v) for pair in expected.values() for v in pair]
    row = dict(index=index, mode=mode, before=sha256(raw[0]).hexdigest(), after=sha256(raw[1]).hexdigest(),
               observations=sha256("".join(hashes).encode()).hexdigest(),
               changed=sum(n > 0 for n in deltas.values()), violations=len(keys),
               traps=sum(isinstance(t, Trap) for v in expected.values() for part in v for t in part))
    return raw, request, expected, keys, row


def test(index):
    raw, request, expected, keys, row = fixture(index)
    for mode in ("full", "basic", "values"):
        actual = {}
        code, result = evaluate(raw, request, run=True, full=mode == "full", related=True,
                                reuse_values=mode == "values", observations=actual)
        assert code == int(bool(keys)), (index, mode, result)
        assert expected == actual, (index, mode)
        checks = result["checks"]
        assert [r["entry"] for r in checks if r["status"] == "violation"] == keys
        assert all(r["entry"]+" 0..63" in render(result) for r in checks)
        if mode == "full":
            reference = checks, result.get("related")
            assert not result["reused"]
        assert reference == (checks, result.get("related"))
        row[mode] = len(result["reused"])
    part = result.get("related", {})
    row["omitted"] = part.get("omitted", 0)
    assert ("пропущено определений" in render(result)) == bool(row["omitted"])
    return row


def record(path, san):
    assert san == bool(os.getenv("LANE_SANITIZE"))
    path.mkdir()
    cc = sp.check_output(["cc", "--version"], text=True).splitlines()[0]
    (path / "env.json").write_text(json.dumps(dict(cc=cc, seed=SEED, sanitized=san), indent=2)+"\n")
    rows = []
    for i in range(SAN if san else N):
        rows.append(test(i))
        if (i+1) % 24 == 0:
            print("verified", i+1, flush=True)
    write(path / "checks.csv", rows)


def replay(path, san):
    env = json.loads((path / "env.json").read_text())
    assert env["sanitized"] == san and env["seed"] == SEED
    rows = read(path / "checks.csv")
    totals = dict.fromkeys(("changed", "violations", "traps", "basic", "values", "omitted"), 0)
    for i, row in zip(range(SAN if san else N), rows, strict=True):
        expected = fixture(i)[-1]
        assert all(row[k] == str(v) for k,v in expected.items())
        assert 0 == int(row["full"]) <= int(row["basic"]) <= int(row["values"]) <= 6 - int(row["changed"])
        for k in totals:
            totals[k] += int(row[k])
    print(env["cc"], len(rows), totals)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    parser.add_argument("--san", action="store_true")
    args = parser.parse_args()
    if not __debug__ or (args.san and not args.new):
        parser.error("keep assertions, use --san only with --new")
    if args.new:
        record(args.new, args.san)
        replay(args.new, args.san)
    else:
        gcc, clang = [replay(ROOT / name, False) for name in ("gcc", "clang")]
        assert gcc == clang
        for name in ("gcc-san", "clang-san"):
            assert replay(ROOT / name, True) == gcc[:SAN]
