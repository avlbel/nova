"""Time the complete B3 private parser and complete fresh-process --check."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
from statistics import median, quantiles
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import host
import host_time as ht
import linear
import program_check
import tree_host
import verify as v

KEYS = ("python", "lexer", "tree", "clang")
FIELDS = "stage order round case key reps ns rss_kib digest raw_ns transfer_ns".split()
WITH_OLD = ("python", "old", "tree", "prior", "clang")
WITH_SCHEDULE = ("python", "bound", "plan", "bound-clang", "plan-clang")
WITH_EMIT = ("python", "plan", "emit", "plan-clang", "emit-clang")
WITH_RECORDS = ("python", "emit", "records", "emit-clang", "records-clang")
WITH_CALLS = ("python", "records", "calls", "records-clang", "calls-clang")
WITH_VIEWS = ("python", "calls", "views", "calls-clang", "views-clang")
WITH_READERS = (
    "python", "records", "calls", "views", "readers",
    "records-clang", "calls-clang", "views-clang", "readers-clang",
)
WITH_FORWARD = ("python", "readers", "forward", "readers-clang", "forward-clang")
WITH_STORES = (
    "python", "readers", "forward", "stores",
    "readers-clang", "forward-clang", "stores-clang",
)
WITH_PUSH = (
    "python", "readers", "forward", "stores", "push",
    "readers-clang", "forward-clang", "stores-clang", "push-clang",
)
WITH_PLACES = ("python", "push", "places", "push-clang", "places-clang")
WITH_INSTALLED = ("python", "classic", "places", "classic-clang", "places-clang")
WITH_STREAM = (
    "python", "places", "direct", "both", "places-clang", "direct-clang", "both-clang",
)
WITH_ARRAYS = (
    "python", "readers", "forward", "stores", "push", "places",
    "readers-clang", "forward-clang", "stores-clang", "push-clang", "places-clang",
)
MIXED = (WITH_EMIT, WITH_RECORDS, WITH_CALLS, WITH_VIEWS, WITH_READERS, WITH_FORWARD, WITH_STORES, WITH_PUSH, WITH_PLACES, WITH_ARRAYS, WITH_STREAM, WITH_INSTALLED)
WITH_BINDINGS = ("python", "tree", "bound", "clang", "bound-clang")
OLD = "19e01ed9148bc0c98162064466a2161e2ea70af8"
DIGEST = "7d37cba96e37ac61bd1db163b2c60cd3c0bc02eb6045cd87af3591c4b5134030"
ROUNDS = 32


def inputs(keys=KEYS, *, emitter=None):
    cases = dict(linear.sources())
    cases["program"] = program_check.program()
    docs = {
        k: cases[k]
        for k in (
            "small",
            "self",
            "program",
            "lib64",
            "lib1024",
            "early",
            "bad4096",
            "escaped",
        )
    }
    if keys in (WITH_BINDINGS, WITH_SCHEDULE, *MIXED):
        import bind_check

        docs["binder"] = bind_check.program()
    if keys in (WITH_SCHEDULE, *MIXED):
        import order_check
        import order_ref

        docs["order"] = order_check.program()
        docs["chain"] = order_ref.long_chain(256, False)
    if keys in MIXED:
        import emit_check

        docs["emit"] = emit_check.program() if emitter is None else emitter
    return docs


def install(root, keys):
    if keys == WITH_OLD:
        baseline = root / "tree.c"
        data = sp.check_output(
            ["git", "-C", v.HERE, "show", OLD + ":compiler/bootstrap/tree.c"]
        )
        assert sha256(data).hexdigest() == DIGEST
        baseline.write_bytes(data)
    for k in keys:
        folder = root / k
        start = perf_counter_ns()
        if k in ("python", "lexer"):
            cli = host.build(folder, "gcc" if k == "lexer" else None)
        elif k.removesuffix("-clang") == "classic":
            import transfer_time
            import whole_host

            cli = whole_host.build(folder, "clang" if k.endswith("-clang") else "gcc")
            transfer_time.classic(folder)
        elif k.removesuffix("-clang") in ("direct", "both"):
            import stream_time

            cli = stream_time.build(
                folder, "clang" if k.endswith("-clang") else "gcc",
                direct_only=k.startswith("direct"),
            )
        elif k.removesuffix("-clang") in ("emit", "records", "calls", "views", "readers", "forward", "stores", "push", "places"):
            import emit_host

            cli = emit_host.build(
                folder,
                "clang" if k.endswith("-clang") else "gcc",
                records=k.startswith("records"),
                calls=k.startswith("calls"),
                views=k.startswith("views"),
                readers=k.startswith("readers"),
                forward=k.startswith("forward"),
                stores=k.startswith("stores"),
                push=k.startswith("push"),
                places=k.startswith("places"),
            )
            if k.startswith("places") and keys != WITH_INSTALLED:
                import transfer_time

                transfer_time.classic(folder)
        else:
            cc = "gcc" if k in ("tree", "old", "bound", "plan") else "clang"
            adapter = baseline if k in ("old", "prior") else None
            cli = tree_host.build(
                folder,
                cc,
                c_source=adapter,
                bindings=k in ("bound", "bound-clang"),
                schedule=k in ("plan", "plan-clang"),
            )
        elapsed = perf_counter_ns() - start
        size = sum(p.stat().st_size for p in folder.glob("*.so"))
        ht.instrument(cli)
        shutil.copyfile(v.HERE / "tree_hot.py", folder / "hot.py")
        yield k, elapsed, size


def reps(stage, length):
    return 1 if stage == "cli" else 1 + 16383 // length


def measure(folder, stage, name, length):
    n = reps(stage, length)
    hot = stage == "hot"
    args = (
        ["hot.py", str(n)]
        if hot
        else ["nova01.py", "--library", "--check", "sample.nova"]
    )
    env = dict(os.environ, PYTHONHASHSEED="0")
    start = perf_counter_ns()
    p = sp.run(
        [sys.executable, "-S", *args],
        cwd=folder,
        env=env,
        capture_output=True,
        timeout=60,
    )
    wall = perf_counter_ns() - start
    if hot:
        assert not p.returncode and not p.stderr, (folder, p.stderr[:500])
        ns, rss, digest, raw, transfer = p.stdout.decode().split()
        assert 0 < int(ns) <= wall
        return n, int(ns), int(rss), digest, int(raw), int(transfer)
    status = int(name in ("bad4096", "early"))
    assert p.returncode == status and not p.stdout and b"Traceback" not in p.stderr, (
        name,
        p.stderr[:500],
    )
    output, _, rss = p.stderr.rstrip(b"\n").rpartition(b"\n")
    assert bool(output) == bool(status)
    return 1, wall, int(rss), sha256(output).hexdigest(), 0, 0


def installed_hashes(root):
    # Compare independently built installations, before the first warm-up.
    # A single change outside the Python node decoder invalidates the pair.
    result = {}
    changed = {"materialize.py", "tree_adapter.py"}
    for suffix in ("", "-clang"):
        pair = []
        for variant in ("classic", "places"):
            folder = root / (variant + suffix)
            files = {
                str(p.relative_to(folder)): sha256(p.read_bytes()).hexdigest()
                for p in sorted(folder.rglob("*"))
                if p.is_file() and "__pycache__" not in p.parts
            }
            assert {"parser.c", "bootstrap.c", "definitions.c", "emit"} <= files.keys()
            assert tree_host.MODULE in files
            pair.append(files)
            result[folder.name] = {k: files[k] for k in sorted(changed)}
        old, new = pair
        assert old.keys() == new.keys()
        diff = {k for k in old if old[k] != new[k]}
        assert diff == changed, diff
        result["shared" + suffix] = sha256(
            json.dumps({k: old[k] for k in old if k not in changed}, sort_keys=True).encode()
        ).hexdigest()
    return result


def run(root, save, rounds, keys=KEYS):
    assert len(os.sched_getaffinity(0)) == 1
    docs = {k: s.encode() for k, s in inputs(keys).items()}
    env = dict(
        platform=platform.platform(),
        cpu=sorted(os.sched_getaffinity(0)),
        python=sys.version.split()[0],
        revision=sp.check_output(
            ["git", "-C", v.HERE, "rev-parse", "HEAD"], text=True
        ).strip(),
        build=list(install(root, keys)),
        seed=ht.SEED,
        rounds=rounds,
        docs={},
    )
    if keys == WITH_INSTALLED:
        import transfer_time

        env["reference"] = transfer_time.REFERENCE
        env["versions"] = [
            sp.check_output([cc, "--version"], text=True).splitlines()[0]
            for cc in ("gcc", "clang")
        ]
        env["installed"] = installed_hashes(root)
    for name, data in docs.items():
        doc = env["docs"][name] = dict(size=len(data), source=sha256(data).hexdigest())
        for key in keys:
            folder = root / key
            (folder / "sample.nova").write_bytes(data)
            for stage in ("hot", "cli"):
                row = measure(folder, stage, name, len(data))
                assert doc.setdefault(stage, row[3]) == row[3], (name, stage, key)
    save.mkdir()
    (save / "host.json").write_text(json.dumps(env, indent=2) + "\n")
    with (save / "run.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(FIELDS)
        last = None
        for stage, order, r, name, k in ht.schedule(docs, rounds, keys):
            if last != (stage, order, r):
                last = stage, order, r
                out.flush()
                print(*last, flush=True)
            data = docs[name]
            folder = root / k
            (folder / "sample.nova").write_bytes(data)
            row = measure(folder, stage, name, len(data))
            assert row[3] == env["docs"][name][stage]
            writer.writerow((stage, order, r, name, k, *row))


def historical_emitter(revision, *, locals_only=False):
    # The emitter contains the changing B4 type checker. Replay the exact
    # concatenation used for the recorded build, independent of later passes.
    if len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
        raise ValueError("invalid emitter revision")
    parts = (
        "lexer names fields headers literals expr program bind order "
        "signature projection locals scalar"
    )
    def source(part):
        return sp.check_output(
            ["git", "-C", v.HERE, "show", f"{revision}:compiler/bootstrap/{part}.nova"]
        ).decode()

    text = "".join(map(source, parts.split()))
    if locals_only:
        return text
    text += source("emit")
    # The file existed for the earlier standalone probe too. Only a
    # reference in emit.nova made it part of the measured input.
    if "ordered_c(" in text:
        text += source("arithmetic")
    return text


def verify(save, rounds, keys=KEYS):
    env = json.loads((save / "host.json").read_text())
    assert len(env["cpu"]) == 1 and env["rounds"] == rounds and env["seed"] == ht.SEED
    assert [row[0] for row in env["build"]] == list(keys)
    if keys == WITH_INSTALLED:
        import transfer_time

        assert env["reference"] == transfer_time.REFERENCE
        files = env["installed"]
        for key in ("classic", "places"):
            assert files[key] == files[key + "-clang"]
        assert files["classic"]["materialize.py"] == transfer_time.DIGEST
        assert files["classic"].keys() == files["places"].keys() == {"tree_adapter.py", "materialize.py"}
        assert all(files["classic"][k] != files["places"][k] for k in files["classic"])
    docs = env["docs"]
    samples = inputs(keys)
    if keys in MIXED and sha256(samples["emit"].encode()).hexdigest() != docs["emit"]["source"]:
        samples["emit"] = historical_emitter(env["revision"])
    assert list(docs) == list(samples)
    for name, doc in docs.items():
        data = samples[name].encode()
        assert doc["source"] == sha256(data).hexdigest() and doc["size"] == len(data)
    points = {}
    with (save / "run.csv").open() as src:
        reader = csv.reader(src)
        assert next(reader) == FIELDS
        for key, row in zip(ht.schedule(docs, rounds, keys), reader, strict=True):
            stage, order, r, name, k = key
            assert list(map(str, key)) == row[:5] and len(row) == len(FIELDS)
            n, ns, rss = map(int, row[5:8])
            raw, transfer = map(int, row[9:])
            assert n == reps(stage, docs[name]["size"]) and ns > 0 and rss > 0
            assert row[8] == docs[name][stage]
            if stage == "hot" and k not in ("python", "lexer"):
                assert raw > 0 and transfer > 0
            else:
                assert not raw and not transfer
            points[key] = ns / n / 1e6, rss, raw / n / 1e6, transfer / n / 1e6
    print("stage order name key ms KiB q1 ratio q3 wins rss_ratio raw_ms transfer_ms")
    for stage in ("hot", "cli"):
        for order in ("ab", "ba"):
            for name in docs:

                def series(key):
                    return [points[stage, order, r, name, key] for r in range(rounds)]

                for k in keys:
                    data = series(k)
                    ms, rss, raw, transfer = map(median, zip(*data))
                    targets = [("python", k)]
                    if keys == WITH_OLD and k in ("tree", "clang"):
                        targets.append(("old" if k == "tree" else "prior", k + "-prev"))
                    if keys == WITH_BINDINGS and k in ("bound", "bound-clang"):
                        targets.append(("tree" if k == "bound" else "clang", k + "-b3"))
                    if keys == WITH_SCHEDULE and k in ("plan", "plan-clang"):
                        targets.append(
                            ("bound" if k == "plan" else "bound-clang", k + "-bind")
                        )
                    if keys == WITH_EMIT and k in ("emit", "emit-clang"):
                        targets.append(
                            ("plan" if k == "emit" else "plan-clang", k + "-plan")
                        )
                    if keys == WITH_RECORDS and k in ("records", "records-clang"):
                        targets.append(
                            ("emit" if k == "records" else "emit-clang", k + "-emit")
                        )
                    if keys in (WITH_CALLS, WITH_READERS) and k in ("calls", "calls-clang"):
                        targets.append(
                            (k.replace("calls", "records"), k + "-records")
                        )
                    if keys in (WITH_VIEWS, WITH_READERS) and k in ("views", "views-clang"):
                        targets.append(
                            (k.replace("views", "calls"), k + "-calls")
                        )
                    if keys == WITH_READERS and k in ("readers", "readers-clang"):
                        targets.append(
                            (k.replace("readers", "views"), k + "-views")
                        )
                    if "forward" in keys and k in ("forward", "forward-clang"):
                        targets.append(
                            (k.replace("forward", "readers"), k + "-readers")
                        )
                    if "stores" in keys and k in ("stores", "stores-clang"):
                        targets.append(
                            (k.replace("stores", "forward"), k + "-forward")
                        )
                    if "stores" in keys and k in ("push", "push-clang"):
                        targets.append(
                            (k.replace("push", "stores"), k + "-stores")
                        )
                    if keys == WITH_INSTALLED and k.startswith("places"):
                        targets.append((k.replace("places", "classic"), k + "-classic"))
                    if keys == WITH_STREAM and k.startswith(("both", "direct")):
                        name_part = k.removesuffix("-clang")
                        targets.append((k.replace(name_part, "places"), k + "-places"))
                        if name_part == "both":
                            targets.append((k.replace("both", "direct"), k + "-direct"))
                    if "push" in keys and k in ("places", "places-clang"):
                        targets.append(
                            (k.replace("places", "push"), k + "-push")
                        )
                    for baseline, label in targets:
                        times, memory = zip(
                            *(
                                (a[0] / b[0], a[1] / b[1])
                                for a, b in zip(data, series(baseline))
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
                            label,
                            round(ms, 5),
                            rss,
                            *(round(x, 4) for x in q),
                            sum(t < 1 for t in times),
                            round(median(memory), 4),
                            round(raw, 5),
                            round(transfer, 5),
                        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--new", type=Path)
    group.add_argument("--match", type=Path)
    p.add_argument("--small", action="store_true")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--bindings", action="store_true", help="compare B3 and B4")
    mode.add_argument(
        "--sparse", action="store_true", help="compare old and new error transfer"
    )
    mode.add_argument("--schedule", action="store_true", help="compare B4 visit order")
    mode.add_argument("--emit", action="store_true", help="compare the mixed C build")
    mode.add_argument("--records", action="store_true", help="compare generated record functions")
    mode.add_argument("--calls", action="store_true", help="compare generated calls")
    mode.add_argument("--views", action="store_true", help="compare generated views")
    mode.add_argument("--readers", action="store_true", help="compare all mixed B4 stages")
    mode.add_argument("--forward", action="store_true", help="compare shared array calls")
    mode.add_argument("--stores", action="store_true", help="compare exclusive stores")
    mode.add_argument("--push", action="store_true", help="compare bounded array append")
    mode.add_argument("--places", action="store_true", help="compare complete and partial generation")
    mode.add_argument("--arrays", action="store_true", help="compare all B4 array stages")
    mode.add_argument("--installed", action="store_true", help="compare installed --places with the original decoder")
    mode.add_argument("--stream", action="store_true", help="compare B3 decoder variants on --places")
    args = p.parse_args()
    keys = WITH_OLD if args.sparse else WITH_BINDINGS if args.bindings else KEYS
    if args.schedule:
        keys = WITH_SCHEDULE
    if args.emit:
        keys = WITH_EMIT
    if args.records:
        keys = WITH_RECORDS
    if args.calls:
        keys = WITH_CALLS
    if args.views:
        keys = WITH_VIEWS
    if args.readers:
        keys = WITH_READERS
    if args.forward:
        keys = WITH_FORWARD
    if args.stores:
        keys = WITH_STORES
    if args.push:
        keys = WITH_PUSH
    if args.places:
        keys = WITH_PLACES
    if args.arrays:
        keys = WITH_ARRAYS
    if args.stream:
        keys = WITH_STREAM
    if args.installed:
        keys = WITH_INSTALLED
    rounds = 1 if args.small else ROUNDS
    if args.new:
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, rounds, keys)
    verify(args.match or args.new, rounds, keys)
