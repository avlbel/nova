"""Two independent rebuilds of the W and N paths, with the frozen A6 timer."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from collections import Counter

from candidate import generate
from preflight import C, CONFIG, HERE, LAB, SOURCES, TARGETS, NEIGHBORS, edge_cases
from measure import balanced, digest, KINDS, manual, run, series

SEEDS = (31122, 31123)


def keys():
    return ([(t, base) for t in "WN" for base in C] +
            [("W" if key == "wc" else "N", key + "-" + mode)
             for key, modes in TARGETS.items() for mode in modes])


def tested(*, live=False):
    frozen = {(r["task"], r["variant"]): r["sha256"]
              for r in map(json.loads, (LAB / "verified.jsonl").read_text().splitlines())}
    rows = (HERE / "tested.jsonl").read_text().splitlines()
    hashes = {}
    for raw in rows:
        row = json.loads(raw)
        pair = row["task"], row["variant"]
        assert pair not in hashes
        hashes[pair] = row["sha256"]
        if pair[1] in C:
            assert row["full"] == 358 and row["sha256"] == frozen[pair]
            continue
        src, mode = pair[1].split("-")
        assert digest(SOURCES[src].read_bytes()) == row["source"]
        if src == "wc" and mode == "plain":
            assert row["sha256"] == frozen["W", "nova"]
        if live:
            comp, unit = generate(SOURCES[src].read_text(), mode)
            assert digest(unit) == row["c11"] and [list(t) for t in comp.effects] == row["effects"]
        expected = []
        if src == "wc" and mode in ("logic", "both"):
            expected.extend([["feed", "&&", "19:33"], ["feed", "||", "19:21"],
                             ["feed", "&&", "20:12"]])
        if mode in ("update", "both"):
            sites = ["18:32", "20:44"] if src == "wc" else [NEIGHBORS[src][2]]
            expected.extend(["feed", "increment", pos] for pos in sites)
        assert row["effects"] == expected
        counts = Counter(reply[2].decode().split(": Nova")[0] or "ok"
                         for _, _, reply in edge_cases(src))
        if src == "wc":
            counts["stack"] += 1
        checks = row["checks"]
        assert [(x["cc"], x["san"]) for x in checks] == CONFIG
        for item in checks:
            assert item["streams"] == (112 if item["san"] else 358)
            assert item["edges"] == dict(counts)
    assert set(hashes) == set(keys())
    return hashes


def schedule(programs, control, seed):
    assert set(programs) == set(keys())
    pairs = []
    for task, tag in sorted(programs):
        if control:
            bases = [tag] if tag in C or tag.endswith("-plain") else []
        elif tag in C:
            bases = ["byte"] if tag == "wide" else []
        else:
            bases = list(C)
            if not tag.endswith("-plain"):
                bases.append(tag.split("-")[0] + "-plain")
        for base in bases:
            for kind in KINDS:
                pairs.append((task, kind, base, tag))
    assert len(set(pairs)) == len(pairs) == (22 if control else 86)
    yield from balanced(pairs, control, seed)


def make(task, tag, exe):
    if tag in C:
        manual(task, tag, exe)
    else:
        key, mode = tag.split("-")
        unit = run([sys.executable, "-BS", HERE / "candidate.py", mode, SOURCES[key]])
        assert not run(["gcc", "-std=c11", "-O2", "-pedantic-errors", "-x", "c",
                        "-", "-o", exe], input=unit)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("python3 -BS compare.py NEW_DIR")
    ids = keys()
    with TemporaryDirectory() as work:
        series(Path(work), Path(sys.argv[1]), ids, make, seeds=SEEDS,
               families={v: v for _, v in ids}, verified=tested(live=True), assign=schedule)
