"""Measure coverage of a new field profile on frozen files and B4 modules."""

from collections import Counter
from pathlib import Path
import tempfile

import member_coverage
import param_fields
import result_sites
import value_cli


def check(study, expected, remaining):
    if not __debug__:
        raise SystemExit("use Python without -O")
    modules = [("ordered", param_fields.ordered()), ("values", value_cli.module())]
    if study.previous:
        modules.append(("previous", study.previous.module()))
    modules.append(("current", study.module()))
    per_file, lookup = {}, Counter()

    def detail(path, ref, calls, added):
        if path in dict(modules):
            return
        if added:
            per_file[path] = Counter(ref.origins[at] for at in added)
        seen = {}
        kinds, _ = member_coverage.initializers(ref)
        for event in calls:
            site, owner, _, _, form, use, target = event
            if site in seen:
                assert seen[site] == event
                continue
            seen[site] = event
            if target:
                continue
            if form == "id":
                decl = ref.targets[use] - 1
                assert decl >= 0
                form = kinds.get(decl, ref.roles[decl])
            lookup["entity" if owner in ref.tree.entities else "struct", form] += 1

    with tempfile.TemporaryDirectory() as work:
        totals = result_sites.compare(Path(work), modules, study.control, study.candidate,
                                      study.fields.Reference, detail)
    for path, counts in sorted(per_file.items()):
        print("added", path, dict(sorted(counts.items())))
    for key, n in sorted(lookup.items()):
        print("lookup", *key, n)
    files = totals["files"]
    assert files["sites"] == 549 and files["requests"] == 910
    assert files["new"] == 549 - sum(remaining.values()) and lookup == remaining
    assert sum(per_file.values(), Counter()) == expected
    assert files["new"] - files["old"] == sum(expected.values())
    assert files["touched"] == len(per_file) == study.fields.FILES
    for key, _ in modules:
        m = totals[key]
        assert m["accepted"] == 1 and m["old"] == m["new"] == m["sites"]
    assert totals["ordered"]["sites"] == 344 and totals["values"]["sites"] == 405
