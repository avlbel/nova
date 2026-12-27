"""Reconstruct the archived single-check digests from per-file series responses."""

from argparse import ArgumentParser
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import subprocess as sp
import tempfile

import driver_check as dc

HERE = Path(__file__).resolve().parent
TAGS = ("owner-gcc", "owner-clang", "counter-gcc", "counter-clang")


def encoded(status, err):
    assert status in (0, 1, 2)
    assert bool(err) == (status == 2)
    if err:
        assert err[-1:] == b"\n" and err.count(b"\n") == 1
    return b'{"status":%d,"error":%s}\n' % (status, err[:-1] if err else b"null")


def batch(apps, root, names, expected_status=0):
    answer = None
    for app in apps:
        p = sp.run([app, *names], cwd=root, capture_output=True, timeout=30)
        assert p.returncode == expected_status and not p.stderr, (app, p.returncode, p.stderr[:300])
        assert answer is None or answer == p.stdout, app
        answer = p.stdout
    assert answer is not None
    rows = answer.splitlines(keepends=True)
    assert len(rows) == len(names)
    return rows


def replay(root, apps):
    log = (HERE / "diagnostic-results/counter-replay.txt").read_text().splitlines()
    total = calls = admitted = 0
    for index in range(6):
        group = iter(dc.inputs(10000, None if index == 0 else index - 1))
        digest = sha256()
        n = ok = 0
        while texts := list(islice(group, 16)):
            raws = [t.encode() for t in texts]
            names = [str(i) for i in range(len(texts))]
            for key, raw in zip(names, raws, strict=True):
                (root / key).write_bytes(raw)
            rows = batch(apps, root, names)
            calls += 1
            for raw, row in zip(raws, rows, strict=True):
                obj = json.loads(row)
                status, err = obj["status"], obj["error"]
                assert status in (0, 2)
                payload = (json.dumps(err, separators=(",", ":")) + "\n").encode() if err else b""
                assert row == encoded(status, payload)
                digest.update(sha256(raw).digest() + bytes([status]) + sha256(payload).digest())
                n += 1
                ok += status == 0
        ref = log[index].split()
        assert list(map(int, ref[:3])) == [index, n, ok] and digest.hexdigest() == ref[-1]
        print(index, n, ok, digest.hexdigest(), flush=True)
        total += n
        admitted += ok
    assert (total, admitted) == (200575, 5649)
    print("verified", total, admitted, "batches", calls, "profiles", len(apps))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("directory", type=Path)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        replay(Path(work), [args.directory.resolve() / tag for tag in TAGS])
