"""Fingerprint the unlinked C and inspect output on both sides of D130 factoring."""
from argparse import ArgumentParser
import json
from pathlib import Path

import caller
import ir01
import local_scan as scan
from cases import digest, save, stamp, draft
from verify_gate import digit_cases, mutations
from verify_local import check_scan

BASE = Path(__file__).with_name("snapshot.json")
MODES = ("opt", "window", "mask", "local", "branch")


def groups():
    sources = scan.compare.sources()
    agents = json.loads((scan.compare.RADIX / "programs.json").read_text())
    assert set(agents) == set(sources) == {"S", "T"}
    assert all(len(set(rows)) == len(rows) == 6 for rows in agents.values())
    yield "canonical", True, list(sources.values())
    yield "padded", True, [scan.compare.padded(s) for s in sources.values()]
    yield "submitted", True, [s for t in sources for s in agents[t]]
    yield "caller", True, [caller.program(t, caller.SMALL[t]) for t in sources]
    yield "predicates", True, [digit_cases.program(*spec) for spec in digit_cases.cases()]
    yield "drafts", False, [draft(t, i) for t in sources for i in range(6)]
    yield "mutations", False, list(mutations())
    yield "radix3", False, [s.replace("524288", "3") for s in sources.values()]


def emit(src, mode):
    with scan.compiler("window" if mode == "opt" else mode):
        comp, graphs = ir01.optimize(src, library=True, compact=True, digits=mode != "opt")
        code = comp.build(library=True)
        for name, result in comp.trace.items():
            comp.info[name]["ir"] = ir01.report(result, graphs[name], None)
        report = json.dumps(comp.info, indent=2) + "\n"
        return code, report, comp.trace


def snapshot():
    data = {}
    for group, applied, texts in groups():
        rows = {m: [] for m in MODES}
        for src in texts:
            for mode in MODES:
                code, report, trace = emit(src, mode)
                if mode == "opt":
                    assert all("digits" not in v for v in trace.values())
                    opt = code
                elif mode == "window":
                    assert [k for k, v in trace.items() if v["digits"]["applied"]] == (
                        ["work"] if applied else [])
                    assert (code != opt) == applied
                    window, inspect = code, report
                else:
                    assert report == inspect
                    if applied:
                        check_scan(window, code, mode=mode)
                    else:
                        assert code == window
                rows[mode].append((digest(code), digest(report)))
        data[group] = dict(count=len(texts), applied=applied, source=stamp(texts),
                           **{m: stamp(rows[m]) for m in MODES})
    return data


if __name__ == "__main__":
    p = ArgumentParser()
    target = p.add_mutually_exclusive_group()
    target.add_argument("--new", type=Path)
    target.add_argument("--base", type=Path, default=BASE)
    args = p.parse_args()
    if not __debug__ or (args.new and args.new.exists()):
        p.error("keep assertions and choose a fresh path for --new")
    actual = snapshot()
    if args.new:
        save(args.new, actual)
    else:
        expected = json.loads(args.base.read_text())
        assert actual.keys() == expected.keys()
        for group, row in actual.items():
            assert row.keys() == expected[group].keys(), group
            for key, value in row.items():
                assert value == expected[group][key], (group, key)
    print("texts", sum(row["count"] for row in actual.values()), "modes", *MODES)
