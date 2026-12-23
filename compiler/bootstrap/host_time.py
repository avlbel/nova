"""B1. Time CPython list materialization and the complete private check command."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median, quantiles
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import host
import verify as v

KEYS = ("python", "linear", "gcc", "clang")
SEED = 2241
ROUNDS = 24
FIELDS = "stage order round case key reps ns rss_kib wall_ns digest".split()
CONTROL = """
_plain_tail = re.compile(tokens.pattern[tokens.pattern.index("|//") + 1:])

def matches(row):
    for match in tokens.finditer(row):
        yield match
        if match[0] == '"':
            yield from _plain_tail.finditer(row, match.end())
            return

"""
PEAK = """
    status = main()
    with open("/proc/self/status") as f:
        print(next(line.split()[1] for line in f if line.startswith("VmHWM:")), file=sys.stderr)
    sys.exit(status)
"""
# Launch the hot child with only private modules on its import path.
HOT = """
import sys
from time import perf_counter_ns
from syntax01 import Parser
with open("sample.nova",encoding="utf-8") as f:
    source=f.read()
size=len(Parser(source).items)
reps=int(sys.argv[1])
start=perf_counter_ns()
for _ in range(reps):
    assert len(Parser(source).items)==size
ns=perf_counter_ns()-start
with open("/proc/self/status") as f:
    rss=next(line.split()[1] for line in f if line.startswith("VmHWM:"))
print(ns,rss,size)
"""


def cases():
    sources = list(v.corpus())
    yield "small", "fn twice(x: i32) -> i32 { return x + x }\n"
    yield "self", dict(sources)["lexer.nova"]
    yield "repo", "\n".join(s for _, s in sources[:88])
    for n in (64, 1024):
        yield (
            f"lib{n}",
            "".join(
                f"fn inc_{i}(x: i32) -> i32 {{ return x + {i} }}\n" for i in range(n)
            ),
        )
    line = "// Пример с табуляцией\t🙂\n"
    yield "comments", line * ((262144 - 1) // len(line.encode()) + 1)
    yield "early", "@" + "!" * 65536
    for n in (512, 1024, 2048, 4096):
        yield f"bad{n}", '"' + '\\"' * (n // 2)


def instrument(cli):
    folder = cli.parent
    (folder / "hot.py").write_text(HOT)
    src = cli.read_text()
    assert src.count("    sys.exit(main())") == 1
    cli.write_text(src.replace("    sys.exit(main())", PEAK))


def install(root):
    for k in KEYS:
        folder = root / k
        start = perf_counter_ns()
        cli = host.build(folder, k if k in ("gcc", "clang") else None)
        if k == "linear":
            path = folder / "syntax01.py"
            source = path.read_text()
            host.rewrite(source)  # also check fingerprint
            guard = next(
                line.strip()
                for line in source.splitlines()
                if "spans = _escaped_row(" in line
            )
            path.write_text(
                source.replace(guard, "spans = matches(row)").replace(
                    "class Parser:", CONTROL + "class Parser:"
                )
            )
        elapsed = perf_counter_ns() - start
        instrument(cli)
        yield (
            k,
            elapsed,
            (folder / host.MODULE).stat().st_size
            if (folder / host.MODULE).exists()
            else 0,
        )


def parsers(root, keys=KEYS):
    out = {}
    for k in keys:
        spec = importlib.util.spec_from_file_location(
            "syntax_" + k, root / k / "syntax01.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        out[k] = module.Parser
    return out


def test(parsing, random):
    from itertools import chain

    for i, source in enumerate(
        chain((s for _, s in v.corpus()), v.special(), v.fuzz(random, 2242))
    ):
        result = v.Parser(source).items
        for key, parser in parsing.items():
            assert parser(source).items == result, (key, i, source[:80])
    print("checked", i + 1, flush=True)


def schedule(docs, rounds, variants=KEYS):
    rng = Random(SEED)
    for stage in ("hot", "cli"):
        tasks = []
        for r in range(rounds):
            names = list(docs)
            rng.shuffle(names)
            for name in names:
                keys = list(variants)
                rng.shuffle(keys)
                tasks.append((r, name, keys))
        for order in ("ab", "ba"):
            for r, name, keys in tasks:
                for key in keys if order == "ab" else reversed(keys):
                    yield stage, order, r, name, key


def reps(stage, name, size):
    if stage == "cli":
        return 1
    if name.startswith("bad"):
        return (4096 // int(name[3:])) ** 2
    return 1 + 262143 // size


def measure(root, doc, stage, name, key):
    length, tokens, stream, status, answer = doc
    n = reps(stage, name, length)
    folder = root / key
    args = (
        [folder / "hot.py", str(n)]
        if stage == "hot"
        else [folder / "nova01.py", "--library", "--check", "sample.nova"]
    )
    start = perf_counter_ns()
    p = sp.run(
        [sys.executable, "-S", *args], cwd=folder, capture_output=True, timeout=60
    )
    wall = perf_counter_ns() - start
    if stage == "hot":
        assert p.returncode == 0 and not p.stderr, p.stderr[:600]
        ns, peak, total = map(int, p.stdout.split())
        assert total == tokens
        digest = stream
    else:
        assert not p.stdout and p.returncode == status, (
            name,
            key,
            p.returncode,
            p.stderr[:400],
        )
        err, _, rss = p.stderr.rstrip(b"\n").rpartition(b"\n")
        digest = sha256(err).hexdigest()
        assert digest == answer, (name, key, err[:200])
        peak = int(rss)
        ns = wall
    assert 0 < ns <= wall and peak > 0
    return (n, ns, peak, wall, digest)


def run(
    root,
    save,
    small,
    control,
    *,
    setup=install,
    variants=KEYS,
    inputs=cases,
    count=ROUNDS,
):
    info = list(setup(root))
    parsing = parsers(root, variants)
    test(parsing, control)
    if not save:
        return
    assert len(os.sched_getaffinity(0)) == 1
    docs = {}
    examples = dict(inputs())
    for name, s in examples.items():
        data = s.encode()
        reference = v.Parser(s).items
        for k, parser in parsing.items():
            assert parser(s).items == reference
            (root / k / "sample.nova").write_bytes(data)
        p = sp.run(
            [
                sys.executable,
                "-S",
                v.HERE.parent / "nova01.py",
                "--library",
                "--check",
                "sample.nova",
            ],
            cwd=root / "python",
            capture_output=True,
            timeout=60,
        )
        assert not p.stdout and p.returncode in (0, 1) and b"Traceback" not in p.stderr
        if name in ("self", "small", "lib64", "lib1024"):
            assert p.returncode == 0
        docs[name] = (
            len(data),
            len(reference),
            sha256(repr(reference).encode()).hexdigest(),
            p.returncode,
            sha256(p.stderr.rstrip(b"\n")).hexdigest(),
        )
        for stage in ("hot", "cli"):
            for key in variants:
                measure(root, docs[name], stage, name, key)
    rounds = 1 if small else count
    save.mkdir()
    env = dict(
        platform=platform.platform(),
        cpu=sorted(os.sched_getaffinity(0)),
        python=sys.version.split()[0],
        revision=sp.check_output(
            ["git", "-C", v.HERE, "rev-parse", "HEAD"], text=True
        ).strip(),
        docs=docs,
        build=info,
        seed=SEED,
        rounds=rounds,
    )
    (save / "host.json").write_text(json.dumps(env, indent=2) + "\n")
    with (save / "run.csv").open("x", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(FIELDS)
        last = None
        for stage, order, r, name, k in schedule(docs, rounds, variants):
            if last != (stage, order, r):
                last = stage, order, r
                print(*last, flush=True)
                f.flush()
            (root / k / "sample.nova").write_bytes(examples[name].encode())
            out.writerow(
                (stage, order, r, name, k, *measure(root, docs[name], stage, name, k))
            )


def verify(save, small, *, variants=KEYS, inputs=cases, count=ROUNDS):
    env = json.loads((save / "host.json").read_text())
    rounds = 1 if small else count
    assert env["rounds"] == rounds and env["seed"] == SEED and len(env["cpu"]) == 1
    docs = env["docs"]
    assert list(docs) == list(dict(inputs()))
    for name, s in inputs():
        tokens = v.Parser(s).items
        assert docs[name][:3] == [
            len(s.encode()),
            len(tokens),
            sha256(repr(tokens).encode()).hexdigest(),
        ]
    results = {}
    with (save / "run.csv").open() as f:
        reader = csv.reader(f)
        assert next(reader) == FIELDS
        for point, row in zip(schedule(docs, rounds, variants), reader, strict=True):
            stage, order, r, name, k = point
            assert [str(x) for x in point] == row[:5]
            length, _, stream, _, answer = docs[name]
            n, ns, rss, wall = map(int, row[5:9])
            assert len(row) == 10 and n == reps(stage, name, length)
            assert rss > 0 and wall >= ns > 0 and (stage == "hot" or wall == ns)
            assert row[9] == (stream if stage == "hot" else answer)
            results[point] = ns / n / 1e6, rss
    print("stage order name key ms KiB time_p25 time_p50 time_p75 wins rss_ratio")
    for stage in ("hot", "cli"):
        for order in ("ab", "ba"):
            for name in docs:

                def series(key):
                    return [results[stage, order, r, name, key] for r in range(rounds)]

                for k in variants:
                    data = series(k)
                    times, memory = zip(
                        *(
                            (a / c, b / d)
                            for (a, b), (c, d) in zip(data, series("python"))
                        )
                    )
                    q = (
                        quantiles(times, n=4, method="inclusive")
                        if rounds > 1
                        else times * 3
                    )
                    print(
                        stage,
                        order,
                        name,
                        k,
                        *(round(median(v), 6) for v in zip(*data)),
                        *(round(x, 4) for x in q),
                        sum(x < 1 for x in times),
                        round(median(memory), 4),
                    )

    return results


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--new", type=Path)
    group.add_argument("--match", type=Path)
    group.add_argument("--test", action="store_true")
    p.add_argument("--random", type=int, default=3000)
    p.add_argument("--small", action="store_true")
    args = p.parse_args()
    if not args.match:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, args.small, args.random)
    if not args.test:
        verify(args.match or args.new, args.small)
