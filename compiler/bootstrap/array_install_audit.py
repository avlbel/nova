"""Reconcile the 128 published B4 installations without a compiler or installed kits."""
from itertools import product
import json
from pathlib import Path
from hashlib import sha256

HERE = Path(__file__).resolve().parent
FLAGS = ("--split-steps", "--with-series", "--pack-columns", "--split-check", "--array-shrink")
TAGS = ("owner-gcc", "owner-clang", "counter-gcc", "counter-clang")
FILES = ("emit", "check", "prefix.h", "c11.sh", "check-series")


def read(path):
    return json.loads((HERE / path).read_text())


def index(rows):
    results = {}
    for row in rows:
        opts = row["options"]
        key = (row["tag"], *(opt in opts for opt in FLAGS))
        assert not set(opts) - set(FLAGS) and sum(key[1:]) == len(opts)
        assert set(row) == {"tag", "options", "emit", "manifest"}
        assert key not in results, key
        results[key] = row["emit"], row["manifest"]
    return results


def validate(installs):
    got = index(installs)
    prior = index(read("check-install-results/matrix.json"))
    archived = read("array-change/matrix.json")
    assert len(got) == 128 and len(prior) == 64
    for tag, steps, series, pack, split in product(TAGS, *[(False, True)] * 4):
        k = tag, steps, series, pack, split
        assert got[k + (False,)] == prior[k + (False,)], k
        build = archived[tag][f"e{int(steps)}c{int(split)}p{int(pack)}"]
        lines = [(build[f][1] + "  " + f + "\n").encode() for f in FILES]
        full = b"".join(lines)
        assert [len(full), sha256(full).hexdigest()] == build["SHA256SUMS"], k
        expected = full if series else b"".join(lines[:-1])
        assert got[k + (True,)] == (build["emit"][1], sha256(expected).hexdigest()), k
    for tag, steps, series, split, shrink in product(TAGS, *[(False, True)] * 4):
        assert got[tag, steps, series, False, split, shrink] == got[tag, steps, series, True, split, shrink]
    assert len(set(got.values())) == 64


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    validate(read("array-install/matrix.json"))
    print("64 прежних, 64 расширенных. Во всех 64 парах упаковка сохраняет манифест.")
