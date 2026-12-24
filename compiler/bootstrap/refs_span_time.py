"""One source per new process. Compare two --paths builds and charge retries."""

from argparse import ArgumentParser
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from statistics import median

import index_cases as index
import refs_time as base

SEED = 2631
VARIANTS = ("python", "old-gcc", "old-clang", "new-gcc", "new-clang")
ROUNDS = 32


def inputs():
    rows = (base.HERE / "loan-branches.jsonl").read_text().splitlines()
    for raw, (_, text, answer) in zip(rows, index.cases.frozen(), strict=True):
        name = json.loads(raw)["id"]
        group = "short" if answer else "outside"
        yield name, text, answer or index.cases.full(text), group
    for length in (32, 167, 168, 169, 512, 1024):
        text = index.cli.chain(length)
        yield f"chain-{length}", text, ("ok", ("z",)), "old" if length <= 167 else "new"
    for k, copies in ((16, 8), (256, 8), (256, 512), (512, 256)):
        text, answer = index.converging(k, copies)
        group = "new" if k * (copies + 2) > 16 * len(index.tokens(text)) else "old"
        yield f"join-{k}-{copies}", text, answer, group


def validate(name, item, source, answer, group):
    assert set(item) == {"sha256", *VARIANTS}
    assert item["sha256"] == sha256(source.encode()).hexdigest()
    (reference,) = item["python"]
    status, data = reference
    assert status == int(answer[0] != "ok")
    assert base.compact(data, status) == base.refs.wire(answer)[1].decode(), name
    for key in VARIANTS[1:]:
        expected = answer
        if group == "outside":
            expected = "profile"
        elif group == "new" and key.startswith("old-"):
            expected = "limit"
        rc, line = base.refs.wire(expected)
        result = [[rc, line.decode()]] + ([reference] if rc == 2 else [])
        assert item[key] == result, (name, key, item[key][0][1][:200])


def pilot(root, path):
    assert sorted(os.sched_getaffinity(0)) == [0]
    samples = {}
    for name, text, answer, group in inputs():
        raw = text.encode()
        (root / "q.nova").write_bytes(raw)
        ns, status, data = base.invoke(root, None)
        assert status == int(answer[0] != "ok")
        assert base.compact(data, status) == base.refs.wire(answer)[1].decode(), name
        samples[name] = [sha256(raw).hexdigest(), ns]
        print(name, group, len(raw), ns / 1e6, flush=True)
    with path.open("x") as out:
        json.dump(samples, out, indent=2)
        out.write("\n")


def eligible(path):
    samples = json.loads(path.read_text())
    rows = list(inputs())
    assert list(samples) == [name for name, *_ in rows]
    for row in rows:
        name, text, *_ = row
        digest, ns = samples[name]
        assert digest == sha256(text.encode()).hexdigest()
        assert type(ns) is int and ns > 0
        if ns <= 2_000_000_000:
            yield row
        else:
            print("excluded", name, ns)


def report(save, rounds):
    cases = list(eligible(save / "pilot.json"))
    timings, meta = base.read_run(save, rounds, VARIANTS, SEED, cases, validate)
    assert meta["cpu"] == [0]
    assert set(meta["binaries"]) == set(meta["bytes"]) == set(VARIANTS[1:])
    for key in VARIANTS[1:]:
        assert len(bytes.fromhex(meta["binaries"][key])) == 32 and meta["bytes"][key] > 0
    groups = defaultdict(list)
    for name, _, _, group in cases:
        groups[group].append(name)
    assert set(groups) == {"short", "new", "old", "outside"}
    print("counts", {g: len(v) for g, v in groups.items()})
    print("bytes", meta["bytes"])
    print("calls", sum(map(len, timings.values())))
    print("retries", sum(ns > 0 for data in timings.values() for _, ns in data))
    failed = []
    for order in ("ab", "ba"):
        for cc in ("gcc", "clang"):
            for group, names in groups.items():
                observations = []
                higher = []
                for name in names:
                    t = [timings[order, name, key] for key in ("python", "old-" + cc, "new-" + cc)]
                    full, before, after = [[sum(item) for item in rows] for rows in t]
                    vs_old = median(a / b for a, b in zip(after, before, strict=True))
                    vs_full = median(a / b for a, b in zip(after, full, strict=True))
                    stats = [median(row) / 1e6 for row in (full, before, after)]
                    observations.append((*stats, vs_old, vs_full))
                    if vs_old > 1.10:
                        higher.append((name, round(vs_old, 4)))
                    if group == "new":
                        print(name, order, cc, *(round(x, 5) for x in observations[-1]))
                        if max(vs_old, vs_full) > 0.90:
                            failed.append((name, order, cc))
                values = list(map(median, zip(*observations, strict=True)))
                print(group, order, cc, *(round(x, 5) for x in values))
                if group == "short" and values[3] > 1.10:
                    failed.append((group, order, cc))
                if higher:
                    print("over 1.10", order, cc, higher)
    print("failed", failed)
    return failed


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--screen", type=Path)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--pilot", type=Path)
    opt.add_argument("--tools", nargs=4, type=Path)
    opt.add_argument("--small", action="store_true")
    args = opt.parse_args()
    if bool(args.tools) != bool(args.new) or bool(args.pilot) != bool(args.new):
        opt.error("supply --tools OLD_GCC OLD_CLANG NEW_GCC NEW_CLANG and --pilot only with --new")
    rounds = 1 if args.small else ROUNDS
    if args.screen or args.new:
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            if args.screen:
                pilot(root, args.screen)
                return
            assert sorted(os.sched_getaffinity(0)) == [0]
            rows = list(eligible(args.pilot))
            base.run(root, args.new, args.tools, rounds, variants=VARIANTS,
                     seed=SEED, corpus=lambda: rows, check=validate)
            (args.new / "pilot.json").write_bytes(args.pilot.read_bytes())
    report(args.new or args.match, rounds)


if __name__ == "__main__":
    main()
