"""Two independent rebuilds of the W and N paths, with the frozen A6 timer."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from preflight import C, CONFIG, HERE, SOURCES, TARGETS
from measure import balanced, digest, KINDS, manual, run, series

SEEDS = (31122, 31123)


def keys():
    return ([(t, base) for t in "WN" for base in C] +
            [("W" if key == "wc" else "N", key + "-" + mode)
             for key, modes in TARGETS.items() for mode in modes])


def tested():
    rows = (HERE / "tested.jsonl").read_text().splitlines()
    hashes = {}
    for raw in rows:
        row = json.loads(raw)
        pair = row["task"], row["variant"]
        assert pair not in hashes
        hashes[pair] = row["sha256"]
        if pair[1] in C:
            assert row["full"] == 358
            continue
        src, mode = pair[1].split("-")
        assert digest(SOURCES[src].read_bytes()) == row["source"]
        checks = row["checks"]
        assert [(x["cc"], x["san"]) for x in checks] == CONFIG
        for item in checks:
            assert item["streams"] == (112 if item["san"] else 358)
            assert sum(item["edges"].values()) == (325 if src == "wc" else 72)
            assert item["edges"]["ok"] > 0 and len(item["edges"]) == (5 if src == "wc" else 2)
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
               families={v: v for _, v in ids}, verified=tested(), assign=schedule)
