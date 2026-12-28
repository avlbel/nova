"""Balanced full-process comparison with two runs of each control."""

from argparse import ArgumentParser
import csv
from dataclasses import dataclass
from hashlib import sha256
from types import ModuleType
from typing import Callable
import json
import os
from pathlib import Path
import platform
from random import Random
from statistics import median
import subprocess as sp
import sys
import tempfile

import guard_time
import indexed_cli
import indexed_host
import member_host
import node_study
from param_outside import LABELS, profile
import param_time
import snapshot_cli as cli
import snapshot_time as timing

BASE = Path(__file__).resolve().parent
SEED = 29161
ROUNDS = 42
GROUPS = {**param_time.GROUPS, "indexed": (52, 60), "self": (60, 61)}


def inputs():
    texts = param_time.inputs()
    for n in (16, 512):
        for kind, source in zip(("read", "write", "nested", "copy"),
                                indexed_cli.shapes(n), strict=True):
            texts[kind + "Index" + str(n)] = source.encode()
    texts["indexedModule"] = indexed_cli.module().encode()
    assert len(set(texts.values())) == len(texts) == 61
    return texts


@dataclass(frozen=True)
class Study:
    seed: int
    rounds: int
    groups: dict
    corpus: Callable
    candidate: ModuleType
    marker: bytes
    previous: str
    retained: int
    qualify_failures: bool = False
    control: ModuleType = member_host
    promoted: bool = False


INDEXED = Study(SEED, ROUNDS, GROUPS, inputs, indexed_host, b"fn_array_record(", "param-results", 52)


def elements():
    import let_host

    groups = {**GROUPS, "locals": (61, 69), "localModule": (69, 70)}
    return Study(29370, 35, groups, element_inputs, let_host, b"fn_indexed_locals(", "indexed-results", 61)


def element_inputs():
    import let_cli

    texts = inputs()
    for n in (16, 512):
        for kind, source in zip(("read", "write", "nested", "typed"),
                                let_cli.shapes(n), strict=True):
            texts[kind + "Let" + str(n)] = source.encode()
    texts["letModule"] = let_cli.module().encode()
    assert len(set(texts.values())) == len(texts) == 70
    return texts


def results():
    import result_host

    groups = {**elements().groups, "results": (70, 78), "resultModule": (78, 79)}
    return Study(29779, 56, groups, result_inputs, result_host, b"fn_result_locals(", "let-results", 70,
                 qualify_failures=True)


def result_inputs():
    import result_cli
    import result_examples

    texts = element_inputs()
    for n in (16, 512):
        for kind, source in zip(("read", "write", "nested", "typed"),
                                result_examples.shapes(n), strict=True):
            texts[kind + "Result" + str(n)] = source.encode()
    texts["resultModule"] = result_cli.module().encode()
    assert len(set(texts.values())) == len(texts) == 79
    return texts


def profiles():
    import record_host

    groups = dict(results().groups)
    for i, key in enumerate(("value", "array", "method", "record")):
        start = 79 + 9 * i
        groups[key + "Forms"] = (start, start + 8)
        groups[key + "Module"] = (start + 8, start + 9)
    # The existing emit task is the complete generator. Reuse its points.
    groups["generator"] = (11, 12)
    return Study(303116, 56, groups, profile_inputs, record_host, b"fn_record_locals(",
                 "result-cost", 79, qualify_failures=True)


def profile_inputs():
    import array_cli
    import array_examples
    import method_cli
    import method_examples
    import record_cli
    import record_examples
    import value_cli
    import value_examples

    texts = result_inputs()
    for key, examples, build in (
        ("value", value_examples, value_cli), ("array", array_examples, array_cli),
        ("method", method_examples, method_cli), ("record", record_examples, record_cli),
    ):
        for n in (16, 512):
            for i, source in enumerate(examples.shapes(n), 1):
                texts[f"{key}Form{i}_{n}"] = source.encode()
        texts[key + "Module"] = build.module().encode()
    assert list(texts)[11] == "emit" and texts["emit"] == node_study.measured_generator().encode()
    assert len(set(texts.values())) == len(texts) == 115
    return texts


def direct():
    import direct_host
    import record_host

    groups = dict(profiles().groups)
    generator = groups.pop("generator")
    groups.update(directForms=(115, 123), directModule=(123, 124), coreModules=(124, 129),
                  pathsModule=(129, 130), addedModules=(130, 146), generator=generator)
    return Study(314146, 56, groups, direct_inputs, direct_host, b"fn_direct_source(",
                 "record-cost", 115, qualify_failures=True, control=record_host, promoted=True)


def direct_inputs():
    import direct_cli
    import direct_examples
    import direct_sites

    texts = profile_inputs()
    for n in (16, 512):
        for i, source in enumerate(direct_examples.shapes(n), 1):
            texts[f"directForm{i}_{n}"] = source.encode()
    texts["directModule"] = direct_cli.module().encode()
    prior = {"bind_check": "binder", "order_check": "order", "program_check": "program"}
    for name, source in direct_sites.modules():
        if name == "local_check":
            source = node_study.measured_generator(locals_only=True)
        raw = source.encode()
        if name in prior:
            assert raw == texts[prior.pop(name)]
        else:
            texts[name] = raw
    assert not prior and list(texts)[129] == "refs_paths"
    assert len(set(texts.values())) == len(texts) == 146
    return texts


def schedule(names, rounds, seed=SEED):
    assert len(LABELS) == 7 and (rounds == 1 or rounds > 0 and rounds % 7 == 0)
    for order in ("ab", "ba"):
        rng = Random(seed)
        for turn in range(rounds):
            if turn % 7 == 0:
                rows = {}
                for name in names:
                    labels, shifts = list(LABELS), list(range(7))
                    rng.shuffle(labels)
                    rng.shuffle(shifts)
                    rows[name] = labels, shifts
            texts = list(names)
            rng.shuffle(texts)
            for name in texts:
                labels, shifts = rows[name]
                i = shifts[turn % 7]
                block = labels[i:] + labels[:i]
                for label in block if order == "ab" else reversed(block):
                    yield order, turn, name, label


def verify(meta, texts, rounds, study=INDEXED):
    ref = json.loads((BASE / study.previous / "host.json").read_text())
    assert meta["cpu"] == [0] and meta["seed"] == study.seed and meta["rounds"] == rounds
    assert meta["meter"] == ref["meter"] == sha256(timing.METER.read_bytes()).hexdigest()
    assert meta["versions"] == ref["versions"] and meta["python"] == ref["python"]
    builds = meta["builds"]
    assert tuple(builds) == cli.KEYS and builds["python"] == ref["builds"]["python"]
    for cc in ("gcc", "clang"):
        control = builds["old-" + cc]
        role = "new-" if study.promoted else "old-"
        assert control == ref["builds"][role + cc]
        new = builds["new-" + cc]
        assert new.keys() == control.keys()
        changed = {path for path in new if new[path] != control[path]}
        expected = {"parser.c", "_nova_parse.cpython-312-x86_64-linux-gnu.so"}
        if not study.promoted:
            expected.update(("member_values.py", "tree_adapter.py"))
        assert changed == expected, changed
    parser = builds["new-gcc"]["parser.c"]
    assert parser == builds["new-clang"]["parser.c"] != ref["builds"]["new-gcc"]["parser.c"]
    assert list(meta["docs"]) == list(texts)
    hashes = {}
    for name, body in texts.items():
        doc = meta["docs"][name]
        assert doc["sha256"] == sha256(body).hexdigest() and doc["size"] == len(body)
        if name in ref["docs"]:
            assert doc == ref["docs"][name], name
        else:
            assert all(row == ["ok", 0, "", ""] for row in doc["answers"].values())
        hashes[name] = timing.verify(doc["answers"], name)
    assert list(texts)[:study.retained] == list(ref["docs"])
    return hashes


def run(root, folder, rounds, study=INDEXED):
    assert not folder.exists()
    assert os.environ["PYTHONHASHSEED"] == "0" and os.sched_getaffinity(0) == {0}
    sp.run(["gcc", "-O2", "-std=c11", timing.METER, "-o", root / "meter"], check=True)
    envs = cli.install(root, cli.KEYS, control=study.control, candidate=study.candidate,
                       marker=study.marker)
    builds = {key: node_study.hashes(root / key) for key in cli.KEYS}
    texts, docs = study.corpus(), {}
    for name, body in texts.items():
        answers = {}
        for key in cli.KEYS:
            reply, _, _ = timing.measure(root, key, envs[key], body)
            answers[key] = guard_time.unpack(reply)
        docs[name] = dict(size=len(body), sha256=sha256(body).hexdigest(), answers=answers)
    versions = [sp.check_output([cc, "--version"], text=True).splitlines()[0] for cc in ("gcc", "clang")]
    revision = sp.check_output(["git", "-C", BASE, "rev-parse", "HEAD"], text=True).strip()
    meta = dict(cpu=[0], platform=platform.platform(), python=sys.version.split()[0],
                versions=versions, builds=builds, revision=revision, docs=docs,
                meter=sha256(timing.METER.read_bytes()).hexdigest(), seed=study.seed, rounds=rounds)
    verify(meta, texts, rounds, study)
    folder.mkdir()
    (folder / "host.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (folder / "run.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(timing.HEADER)
        last = None
        for order, turn, name, label in schedule(texts, rounds, study.seed):
            if last != (order, turn):
                last = order, turn
                out.flush()
                print(*last, flush=True)
            key = profile(label)
            reply, ns, kib = timing.measure(root, key, envs[key], texts[name])
            assert guard_time.unpack(reply) == docs[name]["answers"][key], (name, label)
            writer.writerow((order, turn, name, label, ns, kib, cli.signature(reply)[:16]))


def report(folder, rounds, study=INDEXED):
    texts = study.corpus()
    hashes = verify(json.loads((folder / "host.json").read_text()), texts, rounds, study)
    points = {}
    with (folder / "run.csv").open() as stream:
        reader = csv.reader(stream)
        assert next(reader) == timing.HEADER
        for event, row in zip(schedule(texts, rounds, study.seed), reader, strict=True):
            order, turn, name, label, ns, kib, digest = row
            assert event == (order, int(turn), name, label) and event not in points
            assert digest == hashes[name][profile(label)]
            points[event] = int(ns), int(kib)
            assert min(points[event]) > 0
    assert len(points) == 2 * len(texts) * len(LABELS) * rounds
    print("counts", len(points), len(texts), rounds)
    misses = []
    for order in ("ab", "ba"):
        for cc in ("gcc", "clang"):
            for i, metric in enumerate(("time", "rss")):
                for group, (lo, hi) in study.groups.items():
                    names = list(texts)[lo:hi]
                    for variant in ("new", "repeat"):
                        def ratio(name, key):
                            return median(points[order, j, name, variant + "-" + cc][i] /
                                          points[order, j, name, key][i] for j in range(rounds))

                        values = {name: ratio(name, "old-" + cc) for name in names}
                        for name, value in values.items():
                            if value > 1.10 and group != "generator":
                                label = "text/" + name if study.qualify_failures else name
                                misses.append((order, cc, metric, label, variant, value))
                        middle = median(values.values())
                        if middle > 1.05:
                            label = "group/" + group if study.qualify_failures else group
                            misses.append((order, cc, metric, label, variant, middle))
                        python = "-" if group == "outside" else "%.5f" % median(
                            ratio(name, "python") for name in names)
                        print(order, cc, metric, group, variant, "%.5f" % middle,
                              "%.5f" % min(values.values()), "%.5f" % max(values.values()), python)
    print("exceeded", len(misses))
    for row in misses:
        print(*row)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    opt.add_argument("--pilot", action="store_true")
    variant = opt.add_mutually_exclusive_group()
    variant.add_argument("--elements", action="store_true", help="include immutable element copies")
    variant.add_argument("--results", action="store_true", help="also include direct call results")
    variant.add_argument("--profiles", action="store_true", help="all receiver profiles and the generator")
    variant.add_argument("--direct", action="store_true", help="direct copies against extended fields")
    args = opt.parse_args()
    study = (direct() if args.direct else profiles() if args.profiles else results() if args.results
             else elements() if args.elements else INDEXED)
    rounds = 1 if args.pilot else study.rounds
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, rounds, study)
    report(args.new or args.match, rounds, study)
