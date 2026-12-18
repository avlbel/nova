"""Recompute the evidence in a fresh directory or check the saved data in place."""
import argparse
import csv
import json
import subprocess as sp
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from impact.compare import compare, snapshot
from impact.probes import observe
from impact.samples import examples

FAIL = {"unknown": "E_UNKNOWN", "borrow": "E_BORROW", "escape": "E_ESCAPE", "syntax": "E_SYNTAX"}


def cli(text, snap):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "case.nova"
        path.write_text(text, encoding="utf-8")
        proc = sp.run([sys.executable, HERE.parent / "nova01.py", "--inspect", "--library", path],
                      capture_output=True, text=True, timeout=15)
        if snap["error"]:
            err = snap["error"]
            message = f"{err['site']}: {err['code']}: {err['message']}"
            assert (proc.returncode, proc.stdout, proc.stderr) == (1, "", f"{path}: {message}\n")
            return {"exit": 1, "stdout": None, "stderr": message}
        assert proc.returncode == 0 and not proc.stderr
        assert json.loads(proc.stdout) == snap["info"]
        return {"exit": 0, "stdout": snap["info"], "stderr": ""}


def collect():
    evidence, observations = {}, []
    for key, pair in examples().items():
        snaps = [snapshot(text) for text in pair]
        diff = compare(*snaps)
        runs = [cli(text, snap) for text, snap in zip(pair, snaps)]
        evidence[key] = {"cli": runs, "diff": diff}
        if key in FAIL:
            assert diff["status"] == "unknown" and not snaps[0]["error"]
            assert snaps[1]["error"]["code"] == FAIL[key]
            continue
        assert diff["status"] == "compared"
        settings = [(2, True)]
        if key == "capacity":
            settings.append((1, True))
        if key == "layout":
            settings.append((2, False))
        for cap, compact in settings:
            for side, text in enumerate(pair):
                for row in observe(key, text, side, cap, compact):
                    observations.append([key, side, cap, int(compact), *row])
    return evidence, observations


def matrix(evidence, observations):
    by_key = {}
    for key, side, cap, compact, fn, label, status, value in observations:
        if not int(compact) or fn in ("link", "slot"):
            continue
        answers = by_key.setdefault((key, fn), [{}, {}])[int(side)]
        assert (cap, label) not in answers
        answers[cap, label] = (status, value)
    for name in examples():
        if name in FAIL:
            continue
        diff = evidence[name]["diff"]
        old, new = (v["stdout"] for v in evidence[name]["cli"])
        assert old.keys() == new.keys()
        for fn in sorted(old):
            a, b = by_key[name, fn]
            assert a and a.keys() == b.keys()
            edited = fn in diff["edited"]
            role = "control" if fn == "stable" else "edited" if edited else "other"
            yield [name, fn, role, int(a != b), int(fn in diff["facts"]), int(fn in diff["review"]),
                   " ".join(sorted(diff["facts"].get(fn, {}))),
                   " > ".join(diff["review"].get(fn, []))]


OBS = "example side capacity compact function input exit observation"
MATRIX = "example function role behavior inspect review fields path"


def save(root):
    root.mkdir()
    evidence, obs = collect()
    (root / "evidence.json").write_text(json.dumps(evidence, indent=2, ensure_ascii=False)+"\n")
    for filename, header, rows in [("observations", OBS, obs), ("matrix", MATRIX, matrix(evidence, obs))]:
        with (root / (filename+".csv")).open("x", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(header.split())
            writer.writerows(rows)


def read(root, name, fields):
    with (root / (name+".csv")).open() as f:
        header, *rows = csv.reader(f)
        assert header == fields.split()
        return rows


def report(root):
    evidence = json.loads((root / "evidence.json").read_text())
    assert evidence.keys() == examples().keys()
    sizes = [0, 0, 0]
    for key, pair in examples().items():
        a, b = (snapshot(text) for text in pair)
        item = evidence[key]
        diff = item["diff"]
        assert diff == compare(a, b)
        for snap, run in zip((a, b), item["cli"], strict=True):
            if err := snap["error"]:
                assert run == {"exit": 1, "stdout": None,
                               "stderr": f"{err['site']}: {err['code']}: {err['message']}"}
            else:
                assert run == {"exit": 0, "stdout": snap["info"], "stderr": ""}
        if key in FAIL:
            assert diff["errors"]["after"]["code"] == FAIL[key]
            print(key, item["cli"][1]["stderr"])
            continue
        for i, data in enumerate(([a["info"], b["info"]], diff["facts"], diff)):
            sizes[i] += len(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode())
    obs = read(root, "observations", OBS)
    rows = read(root, "matrix", MATRIX)
    assert rows == [list(map(str, r)) for r in matrix(evidence, obs)]
    print("observations", len(obs), "rows", len(rows), "bytes (pair/facts/report)", sizes)
    for role in ("all", "edited", "other", "control"):
        group = [r for r in rows if role == "all" or r[2] == role]
        for col, method in ((4, "inspect"), (5, "review")):
            counts = [sum((r[3], r[col]) == pair for r in group)
                      for pair in (("1", "1"), ("1", "0"), ("0", "1"), ("0", "0"))]
            print(role, method, "TP FN FP TN", *counts)
    for r in obs:
        if r[4] in ("link", "slot"):
            print(*r)
    for patch in ("tariff", "invoice"):
        result = {fn: int(value) for name, side, _, _, fn, x, _, value in obs
                  if name == patch and side == "1" and x == "3"}
        print(patch, "invoice", result["invoice"], "refund", result["refund"],
              "local", result["invoice"] == 10, "both", (result["invoice"], result["refund"]) == (10, 5))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path)
    args = parser.parse_args()
    if args.run:
        save(args.run)
    report(args.run or HERE)
