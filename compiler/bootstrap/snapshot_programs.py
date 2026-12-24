"""Programs for end-to-end testing of snapshot reads and invalidation."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_store01 import SETUP, StoreTests, main


def programs():
    class Collector(StoreTests):
        def execute(self, source, trap=None):
            rows.append((source, trap))

    rows = []
    tests = Collector()
    tests.test_foreign_stale_and_snapshots()
    tests.test_multiple_kinds_and_chained_bindings()
    tests.test_condition_evaluates_handle_once()
    tests.test_guard_does_not_authorize_later_invalid_access()
    assert len(rows) == 7
    for i, (src, why) in enumerate(rows):
        yield "store" + str(i), src, why

    yield "reuse", main(SETUP + """
var selected = h
var count: usize = 0
while let x = jobs[selected] && x.cost < 49 {
    if !jobs.delete(selected) { return 1 }
    let fresh = jobs.create(Job { key: 0, cost: x.cost + 1, parent: selected })
    if let old = jobs[selected] { return 2 }
    if let y = jobs[fresh] {
        if y.cost != x.cost + 1 { return 3 }
    } else { return 4 }
    selected = fresh
    count = count + 1
}
if count != 8 || jobs.has(h) { return 5 }
"""), None
    yield "owner", main("""
var old: Job? = none
var i: usize = 0
while i < 32 {
    var s = Store<Job>(8)
    let fresh = s.create(Job { key: 0, cost: i, parent: old })
    if let foreign = s[old] { return 1 }
    if let copy = s[fresh] {
        if copy.cost != i { return 2 }
    } else { return 3 }
    old = fresh
    i = i + 1
}
"""), None
    yield "zero", main("""
var s = Store<Job>(0)
if let x = s[none] { return 1 }
if false && let x = s[s.find(0)] { return 2 }
"""), None
    yield "exact", main(SETUP + """
if let x = jobs[h] {
    var other = Store<Job>(8)
    if let copy = other[h] { return 1 }
    if x.cost == 41 { return 0 }
}
if jobs.has(h) { return 2 }
"""), None
    for name, first, second, reason in (
        ("space", "var s = Store<Job>(9)", "jobs.find(2)", "stack capacity"),
        ("key", "jobs.find(2)", "var s = Store<Job>(9)", "store key out of range"),
        ("stale", "jobs.delete(h)\njobs.read(h)", "jobs.find(2)", "invalid entity handle"),
        ("occupied", "jobs.create(x)", "jobs.find(2)", "occupied store key"),
    ):
        yield name, main(SETUP + f"if let x = jobs[h] {{\n{first}\n{second}\n}}"), reason
