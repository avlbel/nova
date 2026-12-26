"""Count actual targets in the prior six modules and previously unused checks."""

from hashlib import sha256
from importlib import import_module
from pathlib import Path
import tempfile

import direct_cli
import emit_check
import result_sites

# (requests, unique sites, newly linked from call, newly linked from literal)
KNOWN = {
    "local_check": (1193, 751, 0, 0),
    "flow_check": (634, 414, 9, 0),
    "path_check": (913, 591, 29, 0),
    "unit_check": (1086, 706, 29, 0),
    "loan_check": (865, 565, 31, 0),
    "refs_paths": (1525, 993, 38, 2),
}
# All remaining *_check.py with a zero-argument program() as of 34fbffd.
EXTRA = (
    "bind", "expr", "fields", "headers", "index", "literals", "move", "names",
    "order", "origin", "precedence", "program", "projection", "rank", "record_roots",
    "refs", "signature", "span", "substitute",
)


def modules():
    for key in (*KNOWN, *(k + "_check" for k in EXTRA)):
        yield key, import_module(key).program()


def main():
    study = direct_cli.study
    inputs = [("generator", emit_check.program()), ("prior", study.previous.module()),
              ("current", study.module()), *modules()]
    for name, text in inputs:
        print("input", name, len(text.encode()), sha256(text.encode()).hexdigest())

    def detail(name, ref, calls, added):
        seen = {}
        for event in calls:
            site, owner, word, _, kind, _, target = event
            if site in seen:
                assert seen[site] == event
                continue
            seen[site] = event
            if not target:
                print("fallback", name, site, owner, word, kind)

    with tempfile.TemporaryDirectory() as work:
        totals = result_sites.compare(Path(work), inputs, study.control, study.candidate,
                                      study.fields.Reference, detail)
    for name, size, requests in (("generator", 942, 1499), ("prior", 468, 716), ("files", 549, 910)):
        row = totals[name]
        assert row["requests"] == requests and row["sites"] == row["old"] == row["new"] == size
    assert totals["current"]["accepted"] == 1
    assert totals["current"]["sites"] == totals["current"]["new"]
    for name, (calls, sites, direct, literal) in KNOWN.items():
        row = totals[name]
        assert row["accepted"] == 1 and row["requests"] == calls
        assert row["new"] == row["sites"] == sites and row["old"] == sites - direct - literal
        assert (row["call"], row["literal"]) == (direct, literal)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    main()
