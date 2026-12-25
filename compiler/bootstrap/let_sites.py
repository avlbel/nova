"""Cross-check predicted local field pairs against observed --members lookups."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import copy_fields
import let_fields
import member_coverage
import member_host
import param_fields
import snapshot_ref


def observed(ref, calls):
    params = member_coverage.parameters(ref)
    kinds, values = member_coverage.initializers(ref)
    pairs = {}
    for site, owner, name, result, form, use, target in calls:
        if form != "id" or owner in ref.tree.entities:
            continue
        decl = ref.plain[use] - 1
        if kinds.get(decl) != "let/index":
            continue
        if not member_coverage.from_signature(ref, params, values, owner, "let/index", use):
            continue
        assert target == ref.before[site] == 0
        assert ref.tree.records[owner][name] == result
        _, lo, hi, *_ = next(h for h in ref.tree.heads if not h[4] and ref.items[h[0]][0] == owner)
        dest, = [j + 1 for j, _, _ in ref.tree.spans[lo:hi] if ref.items[j][0] == name]
        assert pairs.setdefault(site, dest) == dest
    return pairs


def check(root):
    inputs = [*snapshot_ref.files(copy_fields.BASE, 125), ("ordered", param_fields.ordered())]
    data = "".join(json.dumps(text) + "\n" for _, text in inputs).encode()
    stock = member_coverage.execute(member_coverage.HERE.parent, data)
    previous = None
    for cc in ("gcc", "clang"):
        folder = root / cc
        member_host.build(folder, cc)
        events = member_coverage.execute(folder, data, "origins")
        assert previous is None or previous == events
        previous = events
    totals = {"files": Counter(), "ordered": Counter()}
    digest = sha256()
    for (path, text), (reply, calls), (control, _) in zip(inputs, events, stock, strict=True):
        assert reply == control, path
        if reply[0] != "ok":
            continue
        ref = let_fields.Reference(text)
        pairs = observed(ref, calls)
        assert pairs == {site: dest for site, dest in ref.fields.items() if dest}, path
        digest.update(json.dumps([path, sorted(pairs.items())]).encode())
        counts = totals["ordered" if path == "ordered" else "files"]
        counts.update(accepted=1, fields=len(pairs), touched=int(bool(pairs)))
    assert totals["files"] == {"accepted": 79, "fields": 28, "touched": 9}
    assert totals["ordered"] == {"accepted": 1, "fields": 123, "touched": 1}
    for group, values in totals.items():
        print(group, dict(values))
    print("sites", digest.hexdigest())


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        check(Path(work))
