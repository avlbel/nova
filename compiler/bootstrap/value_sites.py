"""Measure added and remaining B4 field uses, counting each source site once."""

from collections import Counter, defaultdict
from pathlib import Path
import tempfile

import member_coverage
import param_fields
import result_cli
import result_host
import result_sites
import value_cli
import value_fields
import value_host


def check(root):
    modules = [("ordered", param_fields.ordered()), ("results", result_cli.module()),
               ("values", value_cli.module())]
    added_by_file = {}
    remaining = Counter()
    paths = defaultdict(set)

    def detail(path, ref, calls, added):
        if path in dict(modules):
            return
        if added:
            added_by_file[path] = len(added)
        kinds, _ = member_coverage.initializers(ref)
        seen = {}
        for call in calls:
            site, owner, _, _, form, use, target = call
            if target:
                continue
            if site in seen:
                assert seen[site] == call
                continue
            seen[site] = call
            if form == "id":
                decl = ref.targets[use] - 1
                assert decl >= 0
                form = kinds.get(decl, ref.roles[decl])
            key = ("entity" if owner in ref.tree.entities else "struct", form)
            remaining[key] += 1
            paths[key].add(path)

    totals = result_sites.compare(root, modules, result_host, value_host, value_fields.Reference, detail)
    for path, count in sorted(added_by_file.items()):
        print("added", path, count)
    for key, count in sorted(remaining.items()):
        print("lookup", *key, count, len(paths[key]))
    old = totals["files"]
    assert (old["sites"], old["old"], old["new"]) == (549, 272, 440)
    assert old["var"] == 168 and old["let"] == 0 and old["touched"] == 3
    assert sorted(added_by_file.values()) == [46, 61, 61]
    assert sum(remaining.values()) == old["sites"] - old["new"]
    for key, _ in modules:
        m = totals[key]
        assert m["accepted"] == 1 and m["old"] == m["new"] == m["sites"]
    assert totals["ordered"]["sites"] == 344 and totals["results"]["sites"] == 396


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        check(Path(work))
