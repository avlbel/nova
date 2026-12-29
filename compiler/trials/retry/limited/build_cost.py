"""Private Wallet build-cost trial. Reuse the targeted compiler, object and caller controls."""
from argparse import ArgumentParser
import csv
from functools import cache
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import monotonic_ns

from limited import ARMS, LEVELS, emit, units
import cost as old
from cost import (BLOCKS, CC, COLUMNS, FLAGS, KEYS, PARTS, TASKS, compile_object, digest,
                  environment, modules, sim_expected, stamp, vector, wrapper)

SEEDS = (29801, 29802)
PREVIOUS = Path(old.__file__).parent / "checks"


def schedule(seed):
    """Four Williams rows. Shift the initial row across blocks, tasks and compilers."""
    labels = list(ARMS)
    if SEEDS.index(seed):
        labels[1], labels[2] = labels[2], labels[1]
    rng = Random(seed)
    for r in range(4):
        groups = KEYS.copy()
        rng.shuffle(groups)
        for group, (task, cc, b) in enumerate(groups):
            shift = r + b + 2 * (TASKS.index(task) + CC.index(cc))
            order = [labels[(i + shift) % 4] for i in (0, 1, 3, 2)]
            for j, name in enumerate(order):
                yield seed, r, group, task, cc, b, "+".join(order), j, name


@cache
def history():
    return old.checks(PREVIOUS)


def archive_files(archive, texts, write=False):
    """Regenerate the four units per module. Never overwrite an existing archive."""
    if write:
        archive.mkdir()
    raw, exports = {}, {}
    for (task, b), text in texts.items():
        by_arm, names = units(text, task)
        assert tuple(by_arm) == ARMS and len(names) == 26
        exports[task, b] = names
        for arm, code in by_arm.items():
            path = archive / f"{task}-{b}-{arm}.c"
            if arm not in LEVELS:
                assert all(digest(code) == history()[task, cc, b, arm]["source"] for cc in CC)
            if write:
                path.write_bytes(code)
            raw[task, b, arm] = path.read_bytes()
            assert raw[task, b, arm] == code
    assert len(raw) == 48
    return raw, exports


def metadata(folder):
    return json.loads((folder / "environment.json").read_text())


def checks(folder, units=None):
    """Tie both compilers to the same C and to independent exported names and answers."""
    meta, previous = metadata(folder), metadata(PREVIOUS)
    log = (folder / "checked.jsonl").read_bytes()
    assert meta["checked"] == digest(log) and meta["flags"] == list(FLAGS)
    same_tools = all(meta[k] == previous[k] for k in ("cpu", "tools", "flags"))
    result, sources = {}, {}
    for line in log.splitlines():
        row = json.loads(line)
        key = task, cc, b, arm = tuple(row[k] for k in ("task", "cc", "block", "arm"))
        assert key not in result and (task, cc, b) in KEYS and arm in ARMS
        ref = history()[task, cc, b, "stock" if arm in LEVELS else arm]
        assert set(row) == set(ref) and row["bytes"] >= row["text"] > 0
        assert all(row[k] == ref[k] for k in (*PARTS, "simulate", "exports", "public"))
        for k in ("source", "object"):
            assert bytes.fromhex(row[k]).hex() == row[k] and len(row[k]) == 64
        if arm not in LEVELS:
            assert row["source"] == ref["source"]
            if same_tools:
                assert all(row[k] == ref[k] for k in ("object", "text", "bytes"))
        assert sources.setdefault((task, b, arm), row["source"]) == row["source"]
        if units is not None:
            assert digest(units[task, b, arm]) == row["source"]
        result[key] = row
    assert set(result) == {(*k, arm) for k in KEYS for arm in ARMS}
    return result


def save_meta(folder, meta):
    (folder / "environment.json").write_text(json.dumps(meta, indent=1, sort_keys=True) + "\n")


def prepare(vectors, archive, folder):
    raw, names = archive_files(archive, modules(), write=True)
    folder.mkdir()
    meta = environment()
    log = folder / "checked.jsonl"
    with TemporaryDirectory() as work, log.open("x") as out:
        root = Path(work)
        for cc in CC:
            old.caller(root, cc)
            for task in TASKS:
                for b in BLOCKS:
                    inputs = {k: vector(task, vectors, k, b) for k in PARTS}
                    sim = sim_expected(b)
                    for arm in ARMS:
                        info = old.verify_object(root, cc, raw[task, b, arm], names[task, b], inputs, sim)
                        row = dict(task=task, cc=cc, block=b, arm=arm, **info)
                        print(json.dumps(row, sort_keys=True), file=out, flush=True)
                    print("checked", cc, task, b, flush=True)
    save_meta(folder, dict(meta, checked=digest(log.read_bytes())))
    checks(folder, raw)


def generate(task, text, bridge, name):
    if name not in LEVELS:
        return old.generate(task, text, bridge, name)
    code, _ = emit(text, task, levels=LEVELS[name])
    return (code + bridge).encode()


def match_environment(control, run):
    assert run["affinity"] == [0] and run["flags"] == list(FLAGS)
    for field in ("cpu", "tools", "flags", "python", "checked"):
        assert control[field] == run[field]


def measure(archive, folder, runs):
    control = metadata(folder)
    meta = dict(environment(), checked=control["checked"])
    match_environment(control, meta)
    texts = modules()
    raw, _ = archive_files(archive, texts)
    tested = checks(folder, raw)
    bridges = {t: "\n" + wrapper(t, True) for t in TASKS}
    for (t, b, arm), unit in raw.items():
        assert generate(t, texts[t, b], bridges[t], arm) == unit
    runs.mkdir()
    meta["start"] = stamp()
    for seed in SEEDS:
        with TemporaryDirectory() as work, (runs / f"times-{seed}.csv").open("x", newline="") as out:
            root = Path(work)
            w = csv.writer(out, lineterminator="\n")
            w.writerow(COLUMNS)
            for key in schedule(seed):
                _, r, group, t, cc, b, _, j, arm = key
                if group == j == 0:
                    print(stamp(), seed, r, flush=True)
                text, bridge = texts[t, b], bridges[t]
                start = monotonic_ns()
                generated = generate(t, text, bridge, arm)
                emit_ns = monotonic_ns() - start
                unit = raw[t, b, arm]
                assert generated == unit
                obj, unit_ns = compile_object(root, cc, unit, timing=True)
                ref = tested[t, cc, b, arm]
                assert obj == ref["object"] and min(emit_ns, unit_ns) > 0
                w.writerow([*key, ref["source"], obj, ref["text"], emit_ns, unit_ns])
                out.flush()
    save_meta(runs, dict(meta, end=stamp()))


if __name__ == "__main__":
    p = ArgumentParser()
    commands = p.add_subparsers(dest="command", required=True)
    for command, fields in (("prepare", "vectors archive checks"), ("measure", "archive checks runs"),
                            ("restore", "archive checks")):
        sub = commands.add_parser(command)
        for key in fields.split():
            sub.add_argument(key, type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    if args.command == "prepare":
        prepare(args.vectors, args.archive, args.checks)
    elif args.command == "measure":
        measure(args.archive, args.checks, args.runs)
    else:
        raw, _ = archive_files(args.archive, modules(), write=True)
        print("checked", len(checks(args.checks, raw)), "source hashes")
