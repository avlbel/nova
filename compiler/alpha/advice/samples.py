"""Inputs and independent byte-level expectations for A9."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
import sys

from cases import cases

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
sys.path[:0] = [str(LAB), str(LAB / "clients"), str(LAB / "library")]
from play import unit
from verify import ENV
from verify_profile import original_failures, profile_cases
# play adds its clients directory (also containing audit.py) to the front.
sys.path.insert(0, str(HERE))

INSERT = b"&mut "
SITES = {"08": (947, 990, 1033), "12": (915, 958, 1001)}


def changed(source, sites):
    assert list(sites) == sorted(set(sites))
    for index in reversed(sites):
        assert 0 < index < len(source)
        source = source[:index] + INSERT + source[index:]
    return source


def a8():
    for seat, sites in SITES.items():
        name = f"{seat}-1.nova"
        original = (LAB / "library/submissions" / name).read_bytes()
        assert all(original[i:i+4] == b"out)" for i in sites)
        for mask in range(8):
            done = [p for i, p in enumerate(sites) if mask & (1 << i)]
            pending = tuple(p + 5 * sum(x < p for x in done) for p in sites if p not in done)
            source = changed(original, done)
            assert changed(source, pending) == original.replace(b", out)", b", &mut out)")
            yield f"{seat}-{mask}", source, pending, "A8" if mask == 0 else "partial"


def clients(folder):
    for line in (LAB / folder / "log.jsonl").read_text().splitlines():
        row = json.loads(line)
        if not row["index"]:
            continue
        name = row["file"]
        src = (LAB / folder / "submissions" / name).read_bytes()
        if folder == "library":
            src = unit(src, row["use"])
            assert sha256(src).hexdigest() == row["module"]
            if name in ("08-1.nova", "12-1.nova"):
                assert not row["use"]
                continue  # in a8()
        else:
            assert sha256(src).hexdigest() == row["digest"]
        yield name, src, (), "A8" if folder == "library" else "A5"


def fixtures():
    yield from cases()
    for name, src, *_ in profile_cases():
        yield name, src, (), "A4"
    for i, src in enumerate(original_failures()):
        yield f"failure-{i}", src, (), "A4"
    yield from clients("clients")
    yield from clients("library")
    yield from a8()
    yield "loan", (HERE / "loan.nova").read_bytes(), (296,), "example"


def check(path, source):
    p = sp.run([path], input=source, env=ENV, capture_output=True, timeout=30)
    assert not p.stdout and (p.returncode, bool(p.stderr)) in ((0, False), (2, True)), (
        path, p.returncode, p.stdout[:120], p.stderr[:300])
    return p.stderr


def expected(raw, sites):
    if not sites:
        return raw
    info = json.loads(raw)
    assert info["code"] == "B4_PROFILE" and info["reason"] == "body"
    assert 0 < len(sites) <= 8 and raw.endswith(b"}\n")
    obj = dict(insert=INSERT.decode(), at=list(sites), checked=True)
    return raw[:-2] + b',"suggest":' + json.dumps(obj, separators=(",", ":")).encode() + b"}\n"
