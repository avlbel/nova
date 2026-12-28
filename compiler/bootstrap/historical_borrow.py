"""Recheck the pinned B4 loan diagnostics and optionally compare two kits."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

import fixed_diagnostics


# SHA-256 of ordered (source hash, reply hash) pairs from LOAN_ORACLE.md.
# The historical table covers admission and diagnostics, not the C bodies.
ORACLE = "8561feec5cc759a5c16b3f686288db29fbe072badec8caebe739e858913044b7"


def run(cmd, raw=b""):
    result = sp.run(cmd, input=raw, capture_output=True, timeout=30)
    return result.returncode, result.stdout, result.stderr


def single(kit, number, raw, expected):
    status = 2 if expected else 0
    check = run([kit / "check"], raw)
    assert check == (status, b"", expected), (kit, number, "check", check)
    code, body, error = run([kit / "emit", "--diagnostics=json"], raw)
    assert (code, error) == (status, expected), (kit, number, "emit", code, error)
    assert bool(body) == (status == 0), (kit, number, "empty or partial C")
    quiet = run([kit / "emit"], raw)
    assert quiet == (status, body, b""), (kit, number, "quiet emit")
    return body


def series(kit, paths, lines, required):
    app = kit / "check-series"
    if not required and not app.exists():
        return 0
    groups = 0
    for start in range(0, len(paths), 16):
        batch = paths[start:start+16]
        result = run([app, *batch])
        expected = b"".join(lines[start:start+16])
        assert result == (0, expected, b""), (kit, start, "check-series", result)
        groups += 1
    return groups


def audit(folder, kit, before, require_series):
    # Reconstruct the examples in a fresh directory. prepare rejects a mismatch
    # in any source, status, reason, position, span or hash in loan-oracle.csv.
    fixed_diagnostics.prepare(folder)
    inputs, outputs = sha256(), sha256()
    paths, lines = [], []
    counts = Counter()
    for i in range(242):
        path = folder / f"{i}.nova"
        raw = path.read_bytes()
        expected = (folder / f"{i}.json").read_bytes()
        paths.append(path)
        lines.append(expected or b"0\n")
        counts[json.loads(expected)["code"] if expected else "ok"] += 1
        body = single(kit, i, raw, expected)
        if before is not None:
            assert single(before, i, raw, expected) == body, (kit, i, "C changed")
        inputs.update(sha256(raw).digest() + sha256(expected).digest())
        outputs.update(sha256(body).digest())
    assert inputs.hexdigest() == ORACLE
    assert (counts["ok"], counts["B4_BORROW"]) == (85, 129)
    groups = series(kit, paths, lines, require_series)
    if before is not None:
        assert series(before, paths, lines, require_series) == groups
    print("verified", len(paths), "including overlaps", counts["B4_BORROW"],
          "series groups per kit", groups, "compared C", before is not None)
    print("ordered C hashes", outputs.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    args = ArgumentParser()
    args.add_argument("kit", type=Path, help="directory with check and emit")
    args.add_argument("--before", type=Path, help="previous kit of the same profile")
    args.add_argument("--series", action="store_true", help="require check-series in both kits")
    options = args.parse_args()
    with TemporaryDirectory() as work:
        audit(Path(work) / "cases", options.kit, options.before, options.series)
