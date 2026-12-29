"""Replay the fixed B4 decisions for the owner variant with array-shrink."""

from argparse import ArgumentParser
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from array_replay import outputs, project
import driver_check
import emit_check
import node_study
from series_replay import HERE, batch, encoded


def compare(old, new, work, records, expected, seen):
    _, label, size, _, accepted, _, _, _, reference = expected
    decisions = sha256()
    bodies = sha256()
    n = ok = unique = 0
    while group := list(islice(records, 16)):
        paths = []
        for j, (_, raw) in enumerate(group):
            path = work / str(j)
            path.write_bytes(raw)
            paths.append(path)
        # Compare byte for byte before parsing the brief answers.
        rows = batch([old / "check-series", new / "check-series"], work, paths, brief=True)
        for (key, raw), row in zip(group, rows, strict=True):
            obj = json.loads(row)
            status = obj["status"]
            msg = obj["error"]
            err = (json.dumps(msg, separators=(",", ":")) + "\n").encode() if msg else b""
            assert status in (0, 2) and row == encoded(status, err)
            h = sha256(raw).digest()
            decisions.update(h + bytes([status]) + sha256(err).digest())
            n += 1
            if status == 0:
                ok += 1
                if h not in seen:
                    seen.add(h)
                    unique += 1
                    result = outputs(old, raw)
                    assert result == outputs(new, raw), (label, key)
                    code, body, error = result
                    assert code == 0 and body and not error, (label, key, error)
                    bodies.update(h + sha256(body).digest())
    assert (n, ok, decisions.hexdigest()) == (int(size), int(accepted), reference)
    print(label, n, ok, unique, decisions.hexdigest(), bodies.hexdigest(), flush=True)
    return n, ok


def audit(old, new, work):
    def summaries(name):
        data = (HERE / "array-change" / name).read_text().splitlines()
        return [s.split() for s in data if s.startswith("summary ")]

    [frozen] = summaries("project.txt")
    assert compare(old, new, work, project(), frozen, set()) == (145, 47)
    emit_check.program = node_study.measured_generator
    seen = set()
    total = passed = 0
    for i, expected in enumerate(summaries("archive.txt")):
        group = driver_check.inputs(10000, None if i == 0 else i - 1)
        n, ok = compare(old, new, work, enumerate(s.encode() for s in group), expected, seen)
        total += n
        passed += ok
    assert (total, passed) == (200575, 5829)
    print("verified", total, passed, "unique C", len(seen))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    args = ArgumentParser()
    args.add_argument("old", type=Path)
    args.add_argument("new", type=Path)
    options = args.parse_args()
    with TemporaryDirectory() as work:
        audit(options.old.resolve(), options.new.resolve(), Path(work))
