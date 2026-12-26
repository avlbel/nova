"""Measure field lookups actually made in two B4 installations."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import copy_fields
import let_cli
import let_host
import member_coverage
import order_check
import param_fields
import result_fields
import result_host
import result_patch
import snapshot_ref


def observed(ref, calls):
    records = {}
    for at, lo, hi, _, body, _ in ref.tree.heads:
        if not body:
            owner = ref.items[at][0]
            for i, _, _ in ref.tree.spans[lo:hi]:
                records[owner, ref.items[i][0]] = i + 1
    sites = {}
    for site, owner, name, typ, form, use, target in calls:
        assert site is not None and ref.tree.records[owner][name] == typ
        dest = records[owner, name]
        assert ref.targets[site] == target and target in (0, dest)
        assert ref.before[site] in (0, target)
        assert sites.setdefault(site, dest) == dest
    added = {s: d for s, d in sites.items() if not ref.before[s] and ref.targets[s]}
    assert added == {s: d for s, d in ref.fields.items() if d}
    counts = Counter(ref.origins[s] for s in added)
    counts.update(requests=len(calls), sites=len(sites), old=sum(bool(ref.before[s]) for s in sites),
                  new=sum(bool(ref.targets[s]) for s in sites), accepted=1, touched=int(bool(added)))
    assert counts["old"] + counts["let"] + counts["var"] == counts["new"]
    return counts, added, ref.before


def compare(root, modules, control, candidate, reference, detail=None):
    inputs = [*snapshot_ref.files(copy_fields.BASE, 125), *modules]
    data = "".join(json.dumps(text) + "\n" for _, text in inputs).encode()
    stock = member_coverage.execute(member_coverage.HERE.parent, data)
    runs = []
    for name, builder in (("old", control), ("new", candidate)):
        pair = []
        for cc in ("gcc", "clang"):
            folder = root / (name + cc)
            builder.build(folder, cc)
            pair.append(member_coverage.execute(folder, data, "origins"))
        assert pair[0] == pair[1]
        runs.append(pair[0])
    totals = {group: Counter() for group in ("files", *(key for key, _ in modules))}
    digest = sha256()
    for (path, text), (reply, _), (old, previous), (new, calls) in zip(inputs, stock, *runs, strict=True):
        assert old == new == reply, path
        if reply[0] != "ok":
            continue
        ref = reference(text)
        counts, added, before = observed(ref, calls)
        if detail is not None:
            detail(path, ref, calls, added)
        assert previous == [[*event[:-1], before[event[0]]] for event in calls]
        totals[path if path in totals else "files"].update(counts)
        digest.update(json.dumps([path, sorted(added.items())]).encode())
    for name, counts in totals.items():
        print(name, dict(sorted(counts.items())))
    print("sites", digest.hexdigest())
    assert totals["files"]["accepted"] == 79
    return totals


def check(root):
    modules = [("ordered", param_fields.ordered()), ("elements", let_cli.module()),
               ("results", result_patch.ordered(order_check.program()))]
    totals = compare(root, modules, let_host, result_host, result_fields.Reference)
    assert (totals["files"]["sites"], totals["files"]["old"], totals["files"]["new"]) == (549, 261, 272)
    for key, size in (("elements", 379), ("results", 396)):
        assert totals[key]["new"] == totals[key]["sites"] == size
    fixed = totals["ordered"]
    assert fixed["requests"] == 502 and fixed["old"] == 226
    assert fixed["sites"] == fixed["new"] == 344
    assert (fixed["let"], fixed["var"]) == (52, 66)
    assert all(totals[key]["accepted"] == 1 for key, _ in modules)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        check(Path(work))
