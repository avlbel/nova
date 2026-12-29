"""Reissue all 128 B4 configurations from B and check their first conflicting action."""

from argparse import ArgumentParser
from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

import array_front
import array_install
from array_install_audit import FILES, index
from native_time import stamp
from series_install import HERE, TAGS

SIDES = ("B-plain", "B")
BITS = (False, True)
INPUTS = {"check.nova", "generator.nova", "check.c", "generator.c"}


def mode(steps, split, pack):
    return f"e{int(steps)}c{int(split)}p{int(pack)}"


def expected(data, tag, steps, series, pack, split, shrink):
    ref = data[SIDES[shrink]][tag][mode(steps, split, pack)]
    names = FILES if series else FILES[:-1]
    manifest = "".join(ref[name][1] + "  " + name + "\n" for name in names).encode()
    permissions = {n: n in ("emit", "check", "check-series") for n in (*names, "SHA256SUMS")}
    return manifest, permissions


def references(path):
    data = json.loads(path.read_text())
    known = json.loads((HERE / "loan-action/kits.json").read_text())
    assert len(known) == 8 and set(data) == set(SIDES)
    variants = set(product(BITS, repeat=3))
    for shrink, side in enumerate(SIDES):
        assert set(data[side]) == set(TAGS)
        for tag in TAGS:
            row, = [r for r in known if r["tag"] == tag and r["shrink"] is bool(shrink)]
            modes = data[side][tag]
            assert set(modes) == {mode(*k) for k in variants}
            same = {}
            for steps, split, pack in variants:
                key = mode(steps, split, pack)
                files = modes[key]
                assert set(files) == {*FILES, "SHA256SUMS", *INPUTS}
                for name, info in files.items():
                    length, digest = info
                    assert type(length) is int and length > 0
                    assert len(digest) == 64 and bytes.fromhex(digest).hex() == digest
                    if name in INPUTS:
                        assert info == data[side][tag.split("-")[0] + "-gcc"][key][name]
                    if name.endswith(".nova"):
                        assert length <= 131072
                    if name == "SHA256SUMS":
                        full, _ = expected(data, tag, steps, True, pack, split, shrink)
                        assert stamp(full) == info
                    else:
                        phase = (steps if name in ("generator.nova", "generator.c", "emit")
                                 else split if name.startswith("check") else False)
                        assert same.setdefault((name, phase, pack and name == "generator.nova"), info) == info
                if not steps and not split:
                    assert {n: files[n][1] for n in row["b"]} == row["b"]
            for name in ("emit", "check", "check-series"):
                assert same[name, False, False] != same[name, True, False]
    return data


def probes(shrink):
    result = []
    for c in array_front.cases():
        if "~" not in c.marked or c.python != "E_BORROW":
            continue
        error = c.after if shrink else c.before
        if error == "overlap":
            raw, before, after, sites = array_front.expected(replace(c, marked=c.marked.replace("~", "")))
            result.append((raw, after if shrink else before, sites))
    assert len(result) == (18 if shrink else 6)
    return [(array_install.GOOD, b"", []), *result]


def audit(data, root, jobs):
    # The reference kits were emitted by A. All reissues use B with push only.
    from loan_kits import manifest
    kits = root / "B-plain"

    def verify():
        for tag in TAGS:
            files = data["B-plain"][tag]["e0c0p0"]
            assert manifest(kits / tag) == {k: files[k][1] for k in (*FILES, "SHA256SUMS")}

    def lookup(_, *args):
        return expected(data, *args)

    cases = {s: probes(s) for s in BITS}

    def check(kit, series, shrink, work):
        prefix = (kit / "prefix.h").read_bytes()
        paths, lines = [], []
        for i, (raw, error, sites) in enumerate(cases[shrink]):
            array_front.single(kit, prefix, raw, error, sites)
            if series:
                path = work / f"action {i}.nova"
                path.write_bytes(raw)
                paths.append(path)
                lines.append(error or b"0\n")
        if series:
            array_front.series(kit, paths, lines)

    verify()
    array_install.audit(kits, jobs, lookup=lookup, extra=check)
    verify()


def validate(data, rows):
    got = index(rows)
    assert len(got) == 128 and len(set(got.values())) == 64
    for args in product(TAGS, *([BITS] * 5)):
        manifest, _ = expected(data, *args)
        assert got[args] == (manifest.split()[0].decode(), sha256(manifest).hexdigest()), args
    print("128 установок B, 64 разных манифеста. Обе фазы и упаковка сверены.")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--trial", type=Path, default=HERE / "loan-install")
    p.add_argument("--build", action="store_true", help="reissue kits instead of checking saved hashes")
    p.add_argument("--jobs", choices=range(1, 5), type=int, default=1)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    trial = args.trial.resolve()
    data = references(trial / "refs.json")
    if args.build:
        audit(data, trial, args.jobs)
    else:
        validate(data, json.loads((trial / "matrix.json").read_text()))
