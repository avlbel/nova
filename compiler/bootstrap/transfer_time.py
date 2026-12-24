"""Isolated comparison of B3 expression reconstruction, with a fixed input reply."""

from argparse import ArgumentParser
import csv
import gc
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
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
import tracemalloc

import tree_host
import tree_time
import verify as v
import whole_host

HERE = v.HERE
DIGEST = "f7ba0574eaffad459510a232a9f6a6b232e839a320c5a0fbd955246f21cd230b"
ADAPTER = "26a5980458ab324efce360099d6ccd5afee89b3730b158ce322e5042f5e6013f"
REFERENCE = "29e7b8c531284ca20da72a9a8ccb193598b844b4"
ROUNDS = 32
SEED = 2753
FIELDS = "cc order round name variant reps ns".split()

# Applied to a private copy. Keep the original kind, span and depth assertions.
DIRECT = """        if op in ("literal", "id", "string", "none"):
            assert not count and not data
            if op == "none":
                assert word == "none"
                leaf = ()
            else:
                leaf = (literal(at) if op == "string" else word,)
            stack.append((label, Node(pos, op, leaf)))
            continue
        if op != "record" and count == 1:
            key, child = stack.pop()
            assert not key
            args = [child]
        elif op != "record" and count == 2:
            right_key, right = stack.pop()
            left_key, left = stack.pop()
            assert not left_key and not right_key
            args = [left, right]
        else:
            children = stack[len(stack) - count :]
            del stack[len(stack) - count :]
            args = [x for _, x in children]
            if op != "record":
                assert not any(key for key, _ in children)
        if op not in ("unary", "init", "field", "binary"):
            assert data == 0
        if op == "unary":
"""


def reference(name):
    """Keep the original comparison independent of the installed decoder."""
    expected = {"materialize.py": DIGEST, "tree_adapter.py": ADAPTER}[name]
    raw = sp.check_output(
        ["git", "-C", HERE, "show", f"{REFERENCE}:compiler/bootstrap/{name}"]
    )
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"unexpected historical {name}")
    return raw.decode()


def classic(folder, *, scheduled=True):
    # For archived experiments only. A normal --places build never calls Git.
    source = reference("tree_adapter.py")
    mode = "yes" if scheduled else "no"
    source = source.replace("@BINDINGS@", mode).replace("@SCHEDULE@", mode)
    (folder / "tree_adapter.py").write_text(source.replace("@MODULE@", tree_host.MODULE))
    (folder / "materialize.py").write_text(reference("materialize.py"))


def candidate():
    source = reference("materialize.py")
    start = source.index("        children = stack[")
    end = source.index('        elif op == "unary":\n') + len(
        '        elif op == "unary":\n'
    )
    return source[:start] + DIRECT + source[end:]


def load(path):
    spec = spec_from_file_location(path.stem, path)
    result = module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def variants(root):
    path = root / "direct.py"
    path.write_text(candidate())
    base = root / "base.py"
    base.write_text(reference("materialize.py"))
    return {"base": load(base), "direct": load(path)}


def corrupt(module):
    items = [("a", "1:1"), ("b", "1:3"), ("+", "1:5"), ("-", "1:7")]
    a, b = (4, 0, 0, 0, 0), (4, 1, 0, 0, 0)
    plus, neg = (12, 0, 2, 2, 0), (5, 0, 1, 1, 0)
    marked = (4, 0, 0, 0, 1)
    for words in (
        [(4, 0, 1, 0, 0)],
        [a, (4, 1, 0, 1, 0)],
        [(1, 0, 0, 0, 0)],
        [marked],
        [marked, neg],
        [marked, b, plus],
        [a, marked, plus],
        [a, plus],
        [a, b, (12, 0, 1, 2, 0)],
        [a, b, (5, 0, 1, 2, 0)],
        [a, b, (8, 0, 0, 2, 0)],
    ):
        try:
            module.decode(items, 0, len(items), words, None)
        except AssertionError:
            continue
        raise AssertionError(words)


def check(count):
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for mod in variants(root).values():
            corrupt(mod)
        print("corrupt 11 per decoder", flush=True)
        for cc in ("gcc", "clang"):
            folder = root / cc
            tree_host.build(folder, cc)
            (folder / "materialize.py").write_text(candidate())
            sp.run(
                [
                    sys.executable,
                    "-S",
                    HERE / "tree_compare.py",
                    "--child",
                    folder,
                    "--random",
                    str(count),
                ],
                check=True,
            )
            print(cc, "ok", flush=True)


def sources():
    texts = tree_time.inputs(tree_time.WITH_PLACES)
    env = json.loads((HERE / "whole-results/host.json").read_text())
    if sha256(texts["emit"].encode()).hexdigest() != env["docs"]["emit"]["source"]:
        texts["emit"] = tree_time.historical_emitter(env["revision"])
    assert list(texts) == list(env["docs"])
    for key, text in texts.items():
        assert sha256(text.encode()).hexdigest() == env["docs"][key]["source"]
    return texts, env["docs"]


def run(parser, text):
    try:
        p = parser(text).parse()
    except v.Error as err:
        return err.code, err.pos, err.message, err.related
    return p.records, p.entities, p.functions


def digest(result):
    if isinstance(result[1], set):
        result = result[0], sorted(result[1]), result[2]
    return sha256(repr(result).encode()).hexdigest()


def schedule(texts, keys=("base", "direct")):
    rng = Random(SEED)
    for cc in ("gcc", "clang"):
        jobs = []
        for r in range(ROUNDS):
            names = list(texts)
            rng.shuffle(names)
            for name in names:
                pair = list(keys)
                rng.shuffle(pair)
                jobs.append((r, name, pair))
        for order in ("ab", "ba"):
            for r, name, pair in jobs:
                n = tree_time.reps("hot", len(texts[name].encode()))
                for key in pair if order == "ab" else reversed(pair):
                    yield cc, order, r, name, key, n


def measure(save, experiment=None):
    cpu = sorted(os.sched_getaffinity(0))
    assert len(cpu) == 1
    texts, docs = sources()
    env = dict(
        platform=platform.platform(),
        python=sys.version.split()[0],
        cpu=cpu,
        rounds=ROUNDS,
        seed=SEED,
        baseline=DIGEST,
        revision=sp.check_output(
            ["git", "rev-parse", "HEAD"], cwd=HERE, text=True
        ).strip(),
        builds={},
    )
    save.mkdir()
    with (
        tempfile.TemporaryDirectory() as work,
        (save / "run.csv").open("x", newline="") as out,
    ):
        root = Path(work)
        mods = variants(root)
        if experiment:
            mods.update(experiment.variants(root))
            env["adapter"] = experiment.ADAPTER
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(FIELDS)
        for cc in ("gcc", "clang"):
            folder = root / cc
            whole_host.build(folder, cc)
            classic(folder)
            mod = load(folder / "tree_adapter.py")
            adapters = dict.fromkeys(mods, mod)
            if experiment:
                adapters.update(experiment.adapters(folder))
            parse = mod._native.parse
            saved = {k: parse(text) for k, text in texts.items()}
            rows = {}
            env["builds"][cc] = dict(
                version=sp.check_output([cc, "--version"], text=True).splitlines()[0],
                docs=rows,
            )
            for name, text in texts.items():
                expected = run(v.Parser, text)
                assert digest(expected) == docs[name]["hot"]
                peaks = {}
                for key, impl in mods.items():
                    mod = adapters[key]
                    mod._native.parse = lambda _, value=saved[name]: value
                    mod.restore = impl.restore
                    actual = run(mod.Parser, text)
                    assert actual == expected and digest(actual) == docs[name]["hot"]
                    gc.collect()
                    tracemalloc.start()
                    run(mod.Parser, text)
                    peaks[key] = tracemalloc.get_traced_memory()[1]
                    tracemalloc.stop()
                rows[name] = dict(
                    answer=docs[name]["hot"], source=docs[name]["source"], peak=peaks
                )
            for compiler, order, r, name, key, n in schedule(texts, mods):
                if compiler != cc:
                    continue
                text = texts[name]
                mod = adapters[key]
                mod.restore = mods[key].restore
                mod._native.parse = lambda _, value=saved[name]: value
                gc.collect()
                run(mod.Parser, text)
                start = perf_counter_ns()
                for _ in range(n):
                    run(mod.Parser, text)
                ns = perf_counter_ns() - start
                writer.writerow((cc, order, r, name, key, n, ns))
            for adapter in adapters.values():
                adapter._native.parse = parse
            out.flush()
            print(cc, "complete", flush=True)
    (save / "host.json").write_text(json.dumps(env, indent=2) + "\n")


def report(save):
    texts, docs = sources()
    env = json.loads((save / "host.json").read_text())
    assert len(env["cpu"]) == 1 and env["baseline"] == DIGEST
    assert (env["rounds"], env["seed"]) == (ROUNDS, SEED)
    points = {}
    with (save / "run.csv").open() as src:
        reader = csv.reader(src)
        assert next(reader) == FIELDS
        for job, row in zip(schedule(texts), reader, strict=True):
            assert list(map(str, job)) == row[:-1] and int(row[-1]) > 0
            points[job[:-1]] = int(row[-1]) / job[-1] / 1e6
    print("cc name order base_ms direct_ms q1 ratio q3 wins base_peak direct_peak")
    for cc in ("gcc", "clang"):
        for name in texts:
            entry = env["builds"][cc]["docs"][name]
            assert (
                entry["answer"] == docs[name]["hot"]
                and entry["source"] == docs[name]["source"]
            )
            peak = entry["peak"]
            assert min(peak.values()) > 0
            for order in ("ab", "ba"):

                def series(key):
                    return [points[cc, order, i, name, key] for i in range(ROUNDS)]

                a, b = series("base"), series("direct")
                ratios = [y / x for x, y in zip(a, b, strict=True)]
                q = quantiles(ratios, n=4, method="inclusive")
                print(
                    cc,
                    name,
                    order,
                    *(round(x, 5) for x in (median(a), median(b), *q)),
                    sum(x < 1 for x in ratios),
                    peak["base"],
                    peak["direct"],
                )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    mode.add_argument("--check", action="store_true")
    args = opt.parse_args()
    if args.check:
        check(10000)
    else:
        if args.new:
            measure(args.new)
        report(args.match or args.new)
