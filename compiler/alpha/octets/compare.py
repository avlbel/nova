"""A12. Frozen whole-program schedule, including eight A6 ports on each task."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from preflight import LAB, MODES, HERE, TASKS, hashes, sources
from accept import OTHERS, foreign, verified_builds, versions
from measure import BASES, FLAGS, KINDS, balanced, manual, run, series
from audit import emit, summarize

SEEDS = (31181, 31182)
FOREIGN = (*BASES, *OTHERS)


def keys():
    return ([(task, name) for task in TASKS for name in FOREIGN] +
            [(task, tag + "-" + mode) for task, tag in sources() for mode in MODES])


def assigned():
    previous = verified_builds()
    result = {(task, tag): previous[task, tag] for task in TASKS for tag in FOREIGN}
    result.update(hashes())
    assert len(result) == len(keys()) == 86 and set(result) == set(keys())
    return result


def schedule(programs, control, seed):
    assert set(programs) == set(keys())
    pairs = []
    for task, tag in sorted(programs):
        if control:
            bases = [tag] if tag in BASES or tag.endswith("-plain") else []
        elif tag in FOREIGN:
            bases = [] if tag == "byte" else ["byte"]
        else:
            bases = list(BASES)
            if tag.endswith("-bytes"):
                bases.append(tag.removesuffix("-bytes") + "-plain")
        for base in bases:
            for kind in KINDS:
                pairs.append((task, kind, base, tag))
    assert len(set(pairs)) == len(pairs) == (56 if control else 270)
    yield from balanced(pairs, control, seed)


def collect(directory):
    files = sources()
    tools = versions()
    assert tools == json.loads((LAB / "acceptance/machine.json").read_text())["extra"]

    def compile_one(task, tag, exe):
        if tag in BASES:
            manual(task, tag, exe)
        elif tag in OTHERS:
            with TemporaryDirectory(dir=exe.parent) as work:
                foreign(task, tag, exe, Path(work))
        else:
            name, mode = tag.split("-")
            unit = run([sys.executable, "-BS", HERE / "generate.py", mode, files[task, name]])
            assert not run(["gcc", *FLAGS, "-x", "c", "-", "-o", exe], input=unit)

    with TemporaryDirectory() as work:
        families = {tag: tag.split("-")[-1] for _, tag in keys()}
        series(Path(work), directory, keys(), compile_one, seeds=SEEDS, extra=tools,
               families=families, verified=assigned(), assign=schedule)


def verified(directory):
    checks = assigned()
    facts, stats = summarize(directory, keys(), seeds=SEEDS, assign=schedule)
    assert all(r["sha256"] == checks[r["task"], r["variant"]] for r in facts)
    assert (json.loads((directory / "machine.json").read_text())["extra"] ==
            json.loads((LAB / "acceptance/machine.json").read_text())["extra"])
    for i in range(1, len(SEEDS) + 1):
        first = json.loads((directory / str(i) / "warm.json").read_text())
        peak = {(r["task"], r["variant"], r["kind"]): r["rss"] for r in first}
        assert all(r["ns"] > 0 and r["rss"] > 0 for r in first)
        assert len(first) == len(peak) == len(checks)*len(KINDS)
        for group in stats:
            if group["series"] == i:
                group["warm_rss"] = peak[group["task"], group["variant"], group["kind"]]
    return facts, stats


def report(facts, stats):
    controls = [g for g in stats if g["control"]]
    failed = [g for g in controls if not .95 <= g["ratio"] <= 1.05]
    print("pairs", len(stats)*32, "self", len(controls)*32, "failed controls", len(failed), "of", len(controls))
    for g in failed:
        print("control", g["series"], g["task"], g["kind"], g["variant"], round(g["ratio"], 6))

    def peak(task, tag):
        values = []
        for g in stats:
            if g["task"] == task:
                if g["variant"] == tag:
                    values.extend((g["warm_rss"], g["b_rss"]))
                if g["base"] == tag:
                    values.append(g["a_rss"])
        return max(values)

    def worst(task, tag, base, kind=None):
        data = [g["ratio"] for g in stats if not g["control"] and g["task"] == task and
                g["variant"] == tag and g["base"] == base and (kind is None or g["kind"] == kind)]
        assert len(data) == (2 if kind else 4)
        return max(data)

    def fmt(xs):
        return " ".join(f"{r:.5f}" for r in xs)

    print("task client text/plain binary/plain plain/C bytes/C plain/wide bytes/wide peak_plain peak_bytes")
    wins = [0, 0]
    regress = [0, 0]
    passed = [0, 0]
    size = 0
    for task, tag in sorted(sources()):
        plain, new = tag + "-plain", tag + "-bytes"
        direct = [worst(task, new, plain, kind) for kind in KINDS]
        ratios = [worst(task, ident, base) for base in BASES for ident in (plain, new)]
        peaks = [peak(task, ident) for ident in (plain, new)]
        for i in range(2):
            wins[i] += direct[i] <= .95
            regress[i] += direct[i] > 1
            passed[i] += ratios[i] <= 1.1 and peaks[i] <= 32768
        size = max(size, *peaks)
        print(task, tag, fmt(direct+ratios), *peaks)
    print("gain5 text binary", *wins, "slower", *regress, "C110 plain bytes", *passed,
          "peak Nova KiB", size)
    print("allow", not failed and min(wins) == len(sources()) and size <= 32768)
    print("task tag text/C binary/C peak_kib build1_ms build2_ms size text")
    for task, tag in sorted(keys()):
        a, b = [f for f in facts if (f["task"], f["variant"]) == (task, tag)]
        ratios = [worst(task, tag, "byte", kind) for kind in KINDS] if tag != "byte" else []
        print(task, tag, fmt(ratios) if ratios else "- -", peak(task, tag),
              round(a["time_ns"]/1e6, 3), round(b["time_ns"]/1e6, 3), a["size"], a["text"])


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3):
        raise SystemExit("python3 -BS compare.py NEW_RUN [--report|--csv]")
    directory = Path(sys.argv[1])
    if len(sys.argv) == 2:
        collect(directory)
    else:
        facts, stats = verified(directory)
        if sys.argv[2] == "--csv":
            emit(stats)
        else:
            assert sys.argv[2] == "--report"
            report(facts, stats)
