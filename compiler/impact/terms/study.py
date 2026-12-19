"""Replay in a fresh directory, or verify the stored measurements offline."""

import argparse
from hashlib import sha256
from itertools import permutations
import json
import os
from pathlib import Path
import platform
import random
from statistics import median
import subprocess as sp
import sys
from time import perf_counter_ns as now

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.batch.review import Cost, inspect
from impact.terms.registry import Version, packet, resolve, Session, dump
from impact.terms.trace import steps, transmissions, MODES, confirm
from trials.repair.play import token_counter

HERE = Path(__file__).resolve().parent
SEED = 191253
N = 100


def schedule():
    orders = list(permutations(MODES)) * 2
    random.Random(SEED).shuffle(orders)
    return orders


def digest(data):
    return sha256(dump(data).encode()).hexdigest()


def reference():
    outputs = {}
    for step in steps():
        name, text, raw, _ = step
        code, report = inspect(raw, json.loads(text), run=True, chains=True)
        confirm(step, code, report)
        outputs[name] = digest([code, report])
    return outputs


def one(mode, outputs):
    session = Session(memo=mode == "exact")
    for step in steps():
        name, text, raw, _ = step
        cost = Cost()
        hits = session.hits
        start = now()
        v = Version(text)
        msg = packet(v, None if mode == "full" else session.previous)
        code, report = session.check(raw, v, msg, cost=cost)
        ns = now() - start
        confirm(step, code, report)
        assert outputs[name] == digest([code, report])
        yield dict(step=name, ns=ns, hit=session.hits - hits, **vars(cost))


def micro(mode):
    rows = list(steps())
    elapsed = [0, 0, 0]
    for _ in range(N):
        prev = None
        for _, text, *_ in rows:
            a = now()
            v = Version(text)
            b = now()
            msg = packet(v, None if mode == "full" else prev)
            c = now()
            prev = resolve(v, msg, prev)
            d = now()
            for i, t in enumerate((b - a, c - b, d - c)):
                elapsed[i] += t
    return [t / N for t in elapsed]


def capture(folder):
    assert len(os.sched_getaffinity(0)) == 1 and not os.getenv("LANE_SANITIZE")
    folder.mkdir()
    tokens = token_counter()
    wire = {
        m: [[name, len(msg.encode()), tokens(msg)] for name, _, msg in transmissions(m)]
        for m in MODES
    }
    print(wire["link"], flush=True)
    ref = reference()
    print("reference complete", flush=True)
    data = dict(
        ref=ref,
        wire=wire,
        cpu=next(iter(os.sched_getaffinity(0))),
        python=platform.python_version(),
        cc=sp.check_output(["cc", "--version"], text=True).splitlines()[0],
        seed=SEED,
        iterations=N,
    )
    (folder / "meta.json").write_text(json.dumps(data, indent=2) + "\n")
    with (folder / "series.jsonl").open("x") as f:
        for i, order in enumerate([MODES, *schedule()]):
            for mode in order:
                row = dict(block=i, mode=mode, delivery=micro(mode), requests=list(one(mode, ref)))
                if i:
                    print(dump(row), file=f, flush=True)
                print(i, mode, round(sum(x["ns"] for x in row["requests"]) / 1e9, 3), flush=True)


def report(folder, verify=False):
    data = json.loads((folder / "meta.json").read_text())
    rows = [json.loads(line) for line in (folder / "series.jsonl").read_text().splitlines()]
    names = [s[0] for s in steps()]
    assert list(data["ref"]) == names and data["seed"] == SEED and data["iterations"] == N
    assert [(r["block"], r["mode"]) for r in rows] == [
        (i, m) for i, o in enumerate(schedule(), 1) for m in o
    ]
    if verify:
        tokens = token_counter()
        assert reference() == data["ref"]
    for m in MODES:
        wire = data["wire"][m]
        assert [x[:2] for x in wire] == [[n, len(msg.encode())] for n, _, msg in transmissions(m)]
        if verify:
            assert [x[2] for x in wire] == [tokens(msg) for _, _, msg in transmissions(m)]
        selected = [r for r in rows if r["mode"] == m]
        for r in selected:
            assert [x["step"] for x in r["requests"]] == names
            for x, step in zip(r["requests"], steps(), strict=True):
                hit = m == "exact" and step[0] in ("same", "repeat")
                assert x["hit"] == int(hit)
                assert x["builds"] == (0 if hit else 2)
                assert x["launches"] == x["builds"] * len(json.loads(step[1])["checks"])
                assert x["ns"] > x["compile_ns"] >= 0

        def total(key):
            return median(sum(x[key] for x in r["requests"]) for r in selected)

        print(
            m,
            "bytes/tokens",
            sum(t[1] for t in wire),
            sum(t[2] for t in wire),
            "delivery µs",
            [round(median(r["delivery"][i] for r in selected) / 1000, 1) for i in range(3)],
            "elapsed/compile ms",
            *[round(total(k) / 1e6, 2) for k in ("ns", "compile_ns")],
            "builds/launches",
            total("builds"),
            total("launches"),
        )
        if m != "full":
            for base in ("full",) if m == "link" else ("full", "link"):
                for earlier in (True, False):
                    ratios = []
                    for i, o in enumerate(schedule(), 1):
                        if (o.index(base) < o.index(m)) == earlier:
                            a, b = [
                                sum(
                                    x["ns"]
                                    for x in next(
                                        r for r in rows if r["block"] == i and r["mode"] == variant
                                    )["requests"]
                                )
                                for variant in (base, m)
                            ]
                            ratios.append((b / a - 1) * 100)
                    print("vs", base, "AB" if earlier else "BA", round(median(ratios), 2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--new", type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if args.new:
        capture(args.new)
    report(args.new or HERE / "data", args.verify)
