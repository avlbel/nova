"""Confirm the predicted positions against member lookups of accepted libraries."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import copy_fields
import indexed_fields
import member_coverage
import param_fields
import param_host
import snapshot_ref


def expected(ref, group):
    return {i: t for i, t in getattr(ref, group).items() if t}


def check(root, builder, native):
    files = list(snapshot_ref.files(copy_fields.BASE, 125))
    inputs = [*files, ("ordered", param_fields.ordered())]
    data = "".join(json.dumps(text) + "\n" for _, text in inputs).encode()
    stock = member_coverage.execute(member_coverage.HERE.parent, data)
    previous = None
    for cc in ("gcc", "clang"):
        folder = root / cc
        builder.build(folder, cc)
        events = member_coverage.execute(folder, data, "origins")
        assert previous is None or previous == events
        previous = events

    totals = {"files": Counter(), "ordered": Counter()}
    digest = sha256()
    for (path, text), (reply, calls), (control, _) in zip(inputs, events, stock, strict=True):
        assert reply == control, path
        if reply[0] != "ok":
            continue
        ref = indexed_fields.Reference(text)
        arrays = {}
        direct = {}
        params = member_coverage.parameters(ref)
        for site, owner, name, result, form, use, target in calls:
            assert ref.tree.records[owner][name] == result
            assert target == (ref.targets if native else ref.before)[site]
            if use is None or owner in ref.tree.entities:
                continue
            typ = params.get(ref.before[use] - 1)
            if form == "index" and typ == f"Array<{owner}>":
                pairs = arrays
            elif form == "id" and typ == owner:
                pairs = direct
            else:
                continue
            _, lo, hi, *_ = next(h for h in ref.tree.heads
                                  if not h[4] and ref.items[h[0]][0] == owner)
            dest, = [j + 1 for j, _, _ in ref.tree.spans[lo:hi] if ref.items[j][0] == name]
            assert pairs.setdefault(site, dest) == dest
        assert arrays == expected(ref, "fields") and direct == expected(ref, "parameters"), path
        digest.update(json.dumps([path, sorted(arrays.items()), sorted(direct.items())]).encode())
        counts = totals["ordered" if path == "ordered" else "files"]
        counts.update(accepted=1, indexed=len(arrays), parameters=len(direct), touched=int(bool(arrays)))
    assert totals["files"] == {"accepted": 79, "indexed": 27, "parameters": 162, "touched": 17}
    assert totals["ordered"] == {"accepted": 1, "indexed": 56, "parameters": 47, "touched": 1}
    for group, values in totals.items():
        print(group, dict(values))
    print("sites", digest.hexdigest())
    print("linked", native)


if __name__ == "__main__":
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("--native", action="store_true")
    args = opt.parse_args()
    builder = param_host
    if args.native:
        import indexed_host as builder
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), builder, args.native)
