"""B3. Compare sequential decoding and short expression paths on private copies."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median, quantiles
import struct
import subprocess as sp
import sys
import tempfile

import transfer_time as t
import emit_check
import tree_host
import tree_compare

ADAPTER = "26a5980458ab324efce360099d6ccd5afee89b3730b158ce322e5042f5e6013f"
KEYS = ("base", "direct", "stream", "both")
PAIRS = (("both", "base"), ("stream", "base"), ("both", "direct"), ("direct", "base"))


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"review changed source at {old}")
    return text.replace(old, new)


def sequential(direct):
    source = t.candidate()  # Also validates materialize.py before patching it.
    if not direct:
        source = (t.HERE / "materialize.py").read_text()
    source = replace(
        source,
        "from syntax01",
        "import struct\nfrom itertools import islice\nfrom syntax01",
    )
    source = replace(
        source,
        "    si = ni = 0",
        """    # iter_unpack rejects partial rows before the first expression.
    words = struct.iter_unpack("=5Q", nodes)
    total = len(nodes) // struct.calcsize("=5Q")
    si = ni = 0""",
    )
    source = replace(source, "ni < last <= len(nodes)", "ni < last <= total")
    source = replace(source, "nodes[ni:last]", "islice(words, last - ni)")
    return replace(
        source, "ni == len(nodes)", "ni == total and next(words, None) is None"
    )


def adapter(folder):
    if sha256((t.HERE / "tree_adapter.py").read_bytes()).hexdigest() != ADAPTER:
        raise ValueError("review changed tree_adapter.py")
    source = (folder / "tree_adapter.py").read_text()
    return replace(source, 'nodes = list(struct.iter_unpack("=5Q", e))', "nodes = e")


def variants(root):
    mods = {}
    for key in ("stream", "both"):
        path = root / (key + ".py")
        path.write_text(sequential(key == "both"))
        mods[key] = t.load(path)
    return mods


def adapters(folder):
    path = folder / "stream_adapter.py"
    path.write_text(adapter(folder))
    return dict.fromkeys(("stream", "both"), t.load(path))


def install(folder, direct=True):
    path = folder / "tree_adapter.py"
    source = adapter(folder)
    (folder / "materialize.py").write_text(sequential(direct))
    path.write_text(source)


def build(folder, cc, *, direct_only=False):
    import whole_host

    cli = whole_host.build(folder, cc)
    if direct_only:
        (folder / "materialize.py").write_text(t.candidate())
    else:
        install(folder)
    return cli


def malformed(mod):
    t.corrupt(mod)
    items = [
        ("fn", "1:1"),
        ("f", "1:4"),
        ("{", "1:7"),
        ("return", "1:8"),
        ("1", "1:15"),
        ("}", "1:16"),
    ]
    heads = [(1, 0, 0, 0, 2, 5)]
    leaf = struct.pack("=5Q", 2, 4, 0, 0, 0)

    def restore(stop, data):
        return mod.restore(items, heads, [(6, 3, 5, 0, stop, 0, 1, 1)], data, None)

    bodies, ends = restore(1, leaf)
    assert ends == [5] and bodies["f"][0].args[0].args == ("1",)
    for stop, data in (
        (1, leaf[:-1]),
        (1, b""),
        (2, leaf),
        (1, leaf + leaf),
        (2, leaf + leaf),
        (0, leaf),
        (1, leaf + b"x"),
    ):
        try:
            restore(stop, data)
        except (AssertionError, ValueError, struct.error):
            continue
        raise AssertionError((stop, data))


def check():
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for mod in variants(root).values():
            malformed(mod)
        print("per decoder: 11 node and 7 stream refusals", flush=True)
        for cc in ("gcc", "clang"):
            for key in ("stream", "both"):
                folder = root / (cc + "-" + key)
                tree_host.build(folder, cc)
                install(folder, key == "both")
                mod = tree_compare.installed_adapter(folder)
                text = emit_check.program()
                assert t.run(mod.Parser, text) == t.run(t.v.Parser, text)
                sp.run(
                    [
                        sys.executable,
                        "-S",
                        t.HERE / "tree_compare.py",
                        "--child",
                        folder,
                        "--random",
                        "10000",
                    ],
                    check=True,
                )
                print(cc, key, "ok", flush=True)


def report(save):
    texts, docs = t.sources()
    env = json.loads((save / "host.json").read_text())
    assert len(env["cpu"]) == 1 and env["baseline"] == t.DIGEST
    assert (env["rounds"], env["seed"], env["adapter"]) == (t.ROUNDS, t.SEED, ADAPTER)
    points = {}
    with (save / "run.csv").open() as src:
        reader = csv.reader(src)
        assert next(reader) == t.FIELDS
        for job, row in zip(t.schedule(texts, KEYS), reader, strict=True):
            assert list(map(str, job)) == row[:-1] and int(row[-1]) > 0
            points[job[:-1]] = int(row[-1]) / job[-1] / 1e6
    print("cc name order pair ref_ms new_ms q1 median q3 wins ref_peak new_peak")
    for cc in ("gcc", "clang"):
        for name in texts:
            entry = env["builds"][cc]["docs"][name]
            assert (
                entry["answer"] == docs[name]["hot"]
                and entry["source"] == docs[name]["source"]
            )
            peak = entry["peak"]
            assert set(peak) == set(KEYS) and min(peak.values()) > 0
            for order in ("ab", "ba"):

                def series(key):
                    return [points[cc, order, i, name, key] for i in range(t.ROUNDS)]

                for key, base in PAIRS:
                    a, b = series(base), series(key)
                    ratios = [y / x for x, y in zip(a, b, strict=True)]
                    q = quantiles(ratios, n=4, method="inclusive")
                    print(
                        cc,
                        name,
                        order,
                        key + "/" + base,
                        *(round(x, 6) for x in (median(a), median(b), *q)),
                        sum(x < 1 for x in ratios),
                        peak[base],
                        peak[key],
                    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--install", type=Path, help="new directory for the combined --places experiment")
    opt.add_argument("--cc", choices=("gcc", "clang"))
    args = opt.parse_args()
    if args.cc and not args.install:
        opt.error("--cc requires --install")
    if args.install:
        print(build(args.install, args.cc or "gcc"))
    elif args.check:
        check()
    else:
        if args.new:
            t.measure(args.new, sys.modules[__name__])
        report(args.match or args.new)
