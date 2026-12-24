"""Record what the bounded compiler can distinguish on equal-length programs."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import driver_check as dc
from fixed_admission import Compiler, Error, edges

PAIRS = Path(__file__).with_name("profile-pairs.jsonl")


def prepare():
    old = list(edges())
    for label, src in old:
        try:
            Compiler(src).build(library=True)
        except Error as err:
            assert err.code == label, (label, src, err)
        else:
            assert label == "outside", src

    pairs = [json.loads(line) for line in PAIRS.read_text().splitlines()]
    names = set()
    for row in pairs:
        good, bad = row["good"], row["bad"]
        assert good != bad and len(good.encode()) == len(bad.encode()) == row["bytes"]
        names.add((row["family"], row["atom"], good.startswith("//")))
        Compiler(good).build(library=True)
        try:
            Compiler(bad).build(library=True)
        except Error as err:
            assert (err.code, err.pos, list(err.related)) == (
                row["code"],
                row["pos"],
                row["related"],
            ), (row, err)
        else:
            raise AssertionError(row)
    assert len(names) == len(pairs) == 28
    assert Counter(row["code"] for row in pairs) == {"E_MOVE": 16, "E_ESCAPE": 12}
    return old, pairs


def run(exe, raw, valid):
    plain = dc.invoke(exe, raw)
    result = dc.invoke(exe, raw, dc.FLAG)
    status, body, error = result
    assert result[:2] == plain[:2], raw
    assert status or (valid and body), (raw, status)
    info = dc.decode(raw, error) if status else None
    dc.verify(raw.decode(), info)
    return result, info["code"] + "/" + info["reason"] if info else "ok"


def check(executables):
    old, pairs = prepare()
    digest = sha256()

    def observe(text, valid):
        raw = text.encode()
        runs = [run(exe, raw, valid) for exe in executables]
        assert all(r == runs[0] for r in runs), text
        (status, body, error), _ = runs[0]
        for data in (raw, bytes([status]), body, error):
            digest.update(sha256(data).digest())
        return runs[0]

    for label, text in old:
        _, reply = observe(text, label == "outside")
        print("edge", label, reply)
    counts = Counter()
    same = 0
    for row in pairs:
        good, first = observe(row["good"], True)
        bad, second = observe(row["bad"], False)
        # Equality here is a property of the measured version, not a requirement.
        counts[row["family"], first, second, good == bad] += 1
        same += good == bad
    for group, n in sorted(counts.items()):
        print(*group, n)
    print("pairs", len(pairs), "identical", same, "sha256", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("emit", type=Path, nargs="+")
    check([file.resolve() for file in opt.parse_args().emit])
