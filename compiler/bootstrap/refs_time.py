"""Measure single CLI queries, charging a full compiler retry on abstentions."""

from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import random
from statistics import median
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import flow_cases
import refs_check as refs

HERE = Path(__file__).parent.resolve()
CLI = HERE.parent / "nova01.py"
SEED = 2551
KEYS = ("python", "gcc", "clang")
FIELDS = "order round case key ns fallback_ns status response".split()
EXTRA = {
    "typed": ("fn f(z:&i32)->&i32{let r:&i32=z\nreturn r}", "profile", "ok"),
    "live": (
        "fn f(z:&i32)->&i32{let v=Array<i32>()\nlet r=&v[0]\nlet b=v\nreturn r}",
        "profile",
        "E_BORROW",
    ),
    "unknown": ("fn f(a:&i32)->&i32{return missing}", "profile", "E_TYPE"),
    "broken": ("fn f(", "parse", "E_SYNTAX"),
}


def inputs():
    for name, text, answer in flow_cases.frozen():
        assert flow_cases.straight.full(text) == answer
        yield name, text, answer, None
    for name, (text, reason, code) in EXTRA.items():
        answer = flow_cases.straight.full(text)
        assert answer[0] == code
        yield name, text, answer, reason


def schedule(names, rounds, seed=SEED, variants=KEYS):
    for order in ("ab", "ba"):
        rng = random.Random(seed)
        for turn in range(rounds):
            texts = list(names)
            rng.shuffle(texts)
            jobs = []
            for name in texts:
                keys = list(variants)
                rng.shuffle(keys)
                jobs.extend((order, turn, name, key) for key in keys)
            yield from jobs if order == "ab" else reversed(jobs)


def compact(raw, status, *, named=False, target="f"):
    doc = json.loads(raw)
    if status == 0:
        item = {"function": target} if named else {}
        item["returns_ref_from"] = doc[target]["returns_ref_from"]
    else:
        assert status == 1 and doc["source"] == "q.nova"
        item = {key: doc[key] for key in ("code", "message", "pos", "related")}
    return json.dumps({"prediction": item}, separators=(",", ":")) + "\n"


def invoke(root, tool):
    start = perf_counter_ns()
    if tool is None:
        p = sp.run(
            [
                sys.executable,
                "-S",
                CLI,
                "--library",
                "--inspect",
                "--diagnostics",
                "json",
                "q.nova",
            ],
            cwd=root,
            capture_output=True,
            timeout=30,
        )
    else:
        with (root / "q.nova").open("rb") as src:
            p = sp.run([tool], stdin=src, cwd=root, capture_output=True, timeout=30)
    elapsed = perf_counter_ns() - start
    if tool is None and p.returncode == 1:
        assert not p.stdout
        data = p.stderr
    else:
        assert not p.stderr
        data = p.stdout
    return elapsed, p.returncode, data.decode()


def measure(root, tool):
    ns, status, data = invoke(root, tool)
    retry = 0
    response = [[status, data]]
    if tool and status == 2:
        retry, code, result = invoke(root, None)
        response.append([code, result])
    return ns, retry, response


def validate(name, item, source, answer, reason):
    assert item["sha256"] == sha256(source.encode()).hexdigest()
    (cpu,) = item["python"]
    status, data = cpu
    assert status == int(answer[0] != "ok")
    projected = compact(data, status)
    assert projected == refs.wire(answer)[1].decode()
    rc, line = refs.wire(reason or answer)
    expected = [[rc, line.decode()]] + ([cpu] if reason else [])
    assert item["gcc"] == item["clang"] == expected, name


def fingerprint(response):
    return sha256(json.dumps(response, separators=(",", ":")).encode()).hexdigest()


def run(root, save, tools, rounds, *, variants=KEYS, seed=SEED, corpus=inputs, check=validate,
        sample=None):
    cpu = sorted(os.sched_getaffinity(0))
    assert len(cpu) == 1 and os.environ.get("PYTHONHASHSEED") == "0"
    bins = {key: p.resolve(strict=True) for key, p in zip(variants[1:], tools, strict=True)}
    meta = dict(
        cpu=cpu,
        platform=platform.platform(),
        python=sys.version.split()[0],
        versions=[
            sp.check_output([cc, "--version"], text=True).splitlines()[0] for cc in ('gcc', 'clang')
        ],
        seed=seed,
        rounds=rounds,
        revision=sp.check_output(
            ["git", "-C", HERE, "rev-parse", "HEAD"], text=True
        ).strip(),
        binaries={k: sha256(p.read_bytes()).hexdigest() for k, p in bins.items()},
        bytes={k: p.stat().st_size for k, p in bins.items()},
        docs={},
    )
    def collect(name, key):
        if sample is not None:
            return sample(root, bins.get(key), name)
        return measure(root, bins.get(key))

    docs = meta["docs"]
    texts = {}
    path = root / "q.nova"
    for name, text, answer, reason in corpus():
        raw = text.encode()
        path.write_bytes(raw)
        texts[name] = raw
        item = docs[name] = dict(sha256=sha256(raw).hexdigest())
        for key in variants:
            item[key] = collect(name, key)[2]
        check(name, item, text, answer, reason)
    save.mkdir()
    (save / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (save / "run.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(FIELDS)
        last = None
        for order, turn, name, key in schedule(texts, rounds, seed, variants):
            if last != (order, turn):
                last = order, turn
                out.flush()
                print(*last, flush=True)
            path.write_bytes(texts[name])
            ns, retry, response = collect(name, key)
            assert response == docs[name][key], (name, key, response)
            assert path.read_bytes() == texts[name]
            writer.writerow(
                [
                    order,
                    turn,
                    name,
                    key,
                    ns,
                    retry,
                    response[0][0],
                    fingerprint(response),
                ]
            )


def read_run(save, rounds, variants, seed, cases, check):
    meta = json.loads((save / "host.json").read_text())
    assert len(meta["cpu"]) == 1 and (meta["seed"], meta["rounds"]) == (seed, rounds)
    docs = meta["docs"]
    for name, text, answer, reason in cases:
        check(name, docs[name], text, answer, reason)
    names = [name for name, *_ in cases]
    assert list(docs) == names
    timings = defaultdict(list)
    with (save / "run.csv").open() as src:
        reader = csv.reader(src)
        assert next(reader) == FIELDS
        for event, row in zip(schedule(names, rounds, seed, variants), reader, strict=True):
            assert row[:4] == list(map(str, event)) and len(row) == len(FIELDS)
            order, turn, name, key = event
            ns, retry = map(int, row[4:6])
            expected = docs[name][key]
            assert ns > 0 and retry >= 0 and (retry > 0) == (len(expected) == 2)
            assert int(row[6]) == expected[0][0] and row[7] == fingerprint(expected)
            bucket = timings[order, name, key]
            assert len(bucket) == turn
            bucket.append((ns, retry))
    return timings, meta


def read(save, rounds):
    cases = list(inputs())
    timings, meta = read_run(save, rounds, KEYS, SEED, cases, validate)
    groups = defaultdict(list)
    for name, _, answer, reason in cases:
        group = "retry" if reason else "ok" if answer[0] == "ok" else "error"
        groups[group].append(name)
    assert [len(groups[g]) for g in ("ok", "error", "retry")] == [12, 20, 4]
    return groups, timings, meta["docs"]


def messages(groups, docs):
    import tiktoken

    enc = [tiktoken.get_encoding(k) for k in ("o200k_base", "cl100k_base")]
    print("MESSAGES", tiktoken.__version__, "bytes o200k cl100k")
    for group, names in groups.items():
        for key in ("python", "gcc", "compact"):
            totals = [0, 0, 0]
            for name in names:
                item = docs[name]
                status, raw = item["python"][0]
                lines = (
                    [compact(raw, status)]
                    if key == "compact"
                    else [s for _, s in item[key]]
                )
                for s in lines:
                    totals[0] += len(s.encode())
                    for i, codec in enumerate(enc, 1):
                        totals[i] += len(codec.encode_ordinary(s))
            print(group, key, *totals)


def summarize(groups, timings):
    print(
        "TIME group order key min median max primary_ms fallback_ms total_ms python_ms"
    )
    failures = []
    for group, names in groups.items():
        for key in ("gcc", "clang"):
            both = Counter()
            for order in ("ab", "ba"):
                medians = []
                for name in names:
                    native = timings[order, name, key]
                    python = timings[order, name, "python"]
                    ratio = median(
                        sum(x) / sum(y) for x, y in zip(native, python, strict=True)
                    )
                    if group != "retry" and ratio >= 0.90:
                        failures.append((order, key, name))
                    if ratio > 1.10:
                        both[name] += 1
                    medians.append(
                        (
                            ratio,
                            median(x for x, _ in native) / 1e6,
                            median(y for _, y in native) / 1e6,
                            median(map(sum, native)) / 1e6,
                            median(map(sum, python)) / 1e6,
                        )
                    )
                ratios, *ms = zip(*medians, strict=True)
                values = [min(ratios), median(ratios), max(ratios), *map(median, ms)]
                print(group, order, key, *(f"{x:.5f}" for x in values))
            print(
                "over 1.10 twice",
                group,
                key,
                [name for name, c in both.items() if c == 2],
            )
    print("failed groups", failures)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--tools", nargs=2, type=Path)
    opt.add_argument("--small", action="store_true")
    opt.add_argument("--tokens", action="store_true")
    args = opt.parse_args()
    rounds = 1 if args.small else 32
    if bool(args.tools) != bool(args.new):
        opt.error("supply --tools GCC CLANG only for a new run")
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, args.tools, rounds)
    groups, timings, docs = read(args.new or args.match, rounds)
    summarize(groups, timings)
    if args.tokens:
        messages(groups, docs)


if __name__ == "__main__":
    main()
