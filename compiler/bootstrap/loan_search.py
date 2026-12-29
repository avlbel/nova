"""Recheck decisions, overlap coordinates and admitted C in the fixed array sample."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from array_front import Compiler, Error, SITES
from array_front_search import programs


def series(kit, paths):
    p = sp.run([kit / "check-series", *paths], capture_output=True, check=True, timeout=30)
    assert not p.stderr
    return p.stdout.splitlines(keepends=True)


def check_one(kit, raw, expected):
    ok = expected == b"0\n"
    body = b""
    for command in ([kit / "check"], [kit / "emit", "--diagnostics=json"]):
        p = sp.run(command, input=raw, capture_output=True, timeout=15)
        assert (p.returncode, p.stderr) == ((0, b"") if ok else (2, expected)), (raw, p)
        assert bool(p.stdout) == (ok and len(command) == 2), (raw, p)
        body = p.stdout
    return body


def audit(old, new, root):
    rows = list(dict.fromkeys(programs()))
    counts, changed = Counter(), Counter()
    digest = [sha256(), sha256()]
    for start in range(0, len(rows), 16):
        batch = rows[start:start + 16]
        paths = [root / f"{j}.nova" for j in range(len(batch))]
        for path, raw in zip(paths, batch, strict=True):
            path.write_bytes(raw)
        first = series(old, paths)
        second = series(new, paths)
        for i, (raw, a, b) in enumerate(zip(batch, first, second, strict=True), start):
            assert a.endswith(b"\n") and b.endswith(b"\n")
            body = b""
            if a == b"0\n":
                assert b == a
                python_c = Compiler(raw.decode()).build(library=True).encode()
                body = check_one(old, raw, a)
                assert body == check_one(new, raw, b)
                assert SITES.findall(body) == SITES.findall(python_c) and SITES.findall(body)
                counts["ok"] += 1
            else:
                x = json.loads(a)
                counts[x["code"]] += 1
                if x["code"] != "B4_BORROW":
                    assert a == b
                else:
                    y = json.loads(b)
                    assert x["code"] == y["code"] and x["reason"] == y["reason"] == "overlap"
                    try:
                        Compiler(raw.decode()).build(library=True)
                    except Error as err:
                        code, pos = err.code, err.pos
                    else:
                        raise AssertionError(("false rejection", raw))
                    aligned = (x["pos"] == pos, y["pos"] == pos)
                    if a != b:
                        assert not check_one(old, raw, a)
                        assert not check_one(new, raw, b)
                        print("delta", i, code, pos, a.decode().strip(), b.decode().strip())
                    changed[code, a != b, aligned[0], aligned[1]] += 1
                    if code == "E_BORROW":
                        assert not aligned[0] or aligned[1], (raw, pos, x, y)
            for h, row in zip(digest, (a, b), strict=True):
                for data in (raw, row, body):
                    h.update(sha256(data).digest())
    assert len(rows) == 7620 and counts["ok"] == 939
    print("seed 28221, 12000 draws, unique", len(rows), dict(counts))
    print("code, changed, A matches, B matches", dict(changed))
    for label, h in zip(("A", "B"), digest, strict=True):
        print(label, "source, check-series, admitted C", h.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    args = ArgumentParser()
    args.add_argument("old", type=Path)
    args.add_argument("new", type=Path)
    options = args.parse_args()
    with TemporaryDirectory() as work:
        audit(options.old, options.new, Path(work))
