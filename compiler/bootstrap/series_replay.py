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


def expand(data, n, result):
    """Reject incomplete and noncanonical responses before using a decision."""
    if result not in (0, 1) or not 1 <= n <= 16 or not data.endswith(b"\n"):
        raise ValueError("invalid batch")
    lines = data[:-1].split(b"\n")
    if len(lines) != n:
        raise ValueError("wrong number of responses")
    records, failed = [], False
    for line in lines:
        if line in (b"0", b"1"):
            code = int(line)
            failed |= code == 1
            records.append(encoded(code, b""))
            continue
        if not line.startswith(b"{") or len(line) > 191:
            raise ValueError("expected refusal")
        diagnostic = json.loads(line.decode())
        if (list(diagnostic) != ["code", "reason", "pos", "span"]
                or json.dumps(diagnostic, separators=(",", ":")).encode() != line
                or not all(isinstance(diagnostic[k], str) and diagnostic[k] for k in ("code", "reason"))):
            raise ValueError("invalid refusal")
        pos, span = diagnostic["pos"], diagnostic["span"]
        if pos is None:
            if span is not None:
                raise ValueError("unexpected span")
        elif not (isinstance(pos, str) and isinstance(span, list) and len(span) == 2
                  and all(type(x) is int for x in span) and 0 <= span[0] <= span[1] <= 131072):
            raise ValueError("invalid coordinates")
        records.append(encoded(2, line + b"\n"))
    if failed != bool(result):
        raise ValueError("inconsistent status")
    return b"".join(records)


def batch(apps, root, names, expected_status=0, *, brief=False):
    answer = None
    for app in apps:
        p = sp.run([app, *names], cwd=root, capture_output=True, timeout=30)
        assert p.returncode == expected_status and not p.stderr, (app, p.returncode, p.stderr[:300])
        assert answer is None or answer == p.stdout, app
        answer = p.stdout
    assert answer is not None
    if brief:
        answer = expand(answer, len(names), expected_status)
    rows = answer.splitlines(keepends=True)
    assert len(rows) == len(names)
    return rows


def replay(root, apps, brief=False):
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
            rows = batch(apps, root, names, brief=brief)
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
    opt.add_argument("--brief", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        replay(Path(work), [args.directory.resolve() / tag for tag in TAGS], args.brief)
