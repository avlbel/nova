"""Replay actual --focus queries on a frozen set of independently checkable files."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
from io import StringIO
from itertools import combinations
import json
from pathlib import Path
from statistics import median
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).parent.resolve()
ROOT = HERE.parents[1]
LIST = ROOT / "compiler/bootstrap/diagnostic-results/refs-corpus.csv"
SAVE = HERE / "focus-files.csv"
CLI = "6826b6fdc130e7f3b9ceec39bb788a6d6e0f09d7"
CMD = "python3 -S nova01.py sample.nova --library --inspect --partial --diagnostics=json"
ENCODINGS = ("o200k_base", "cl100k_base")
COSTS = "cat input cmd full packed request answer".split()


def git(*args):
    return sp.check_output(["git", "-C", ROOT, *args])


def digest(text):
    return sha256(text.encode()).hexdigest()


def compact(doc):
    return json.dumps(doc, separators=(",", ":")) + "\n"


def manifest():
    with LIST.open() as src:
        items = [row for row in csv.DictReader(src) if row["compiler"] == "ok"]
    assert len(items) == len({row["blob"] for row in items}) == 79
    assert sum(int(row["functions"]) for row in items) == 282
    return items


def prepare(folder):
    for line in git("ls-tree", CLI + ":compiler").decode().splitlines():
        meta, name = line.split("\t")
        if not name.startswith("test_") and name.endswith((".py", ".h")):
            mode, kind, oid = meta.split()
            assert kind == "blob" and mode.startswith("100") and Path(name).name == name
            (folder / name).write_bytes(git("cat-file", "blob", oid))


def run(folder, cmd):
    p = sp.run([sys.executable, *cmd.split()[1:]], cwd=folder, env={"PATH": ""},
               capture_output=True, timeout=30)
    assert p.returncode == 0 and not p.stderr, (cmd, p.returncode, p.stderr)
    return p.stdout.decode()


def measure(folder):
    import tiktoken

    print("tiktoken", tiktoken.__version__)
    encoders = {key: tiktoken.get_encoding(key) for key in ENCODINGS}
    prepare(folder)
    for row in manifest():
        path, blob = row["path"], row["blob"]
        assert git("rev-parse", "3284d96:" + path).decode().strip() == blob
        data = git("cat-file", "blob", blob)
        assert len(data) == int(row["bytes"])
        (folder / "sample.nova").write_bytes(data)
        text = data.decode()
        plain = run(folder, CMD.replace(" --partial", ""))
        checked = json.loads(plain)
        assert len(checked) == int(row["functions"])
        full = run(folder, CMD)
        doc = dict(status="complete", sha256=digest(text), checked=checked, unknown={})
        assert json.loads(full) == doc
        packed = compact(doc)
        for name in checked:
            assert name.isidentifier()
            request = CMD + " --focus " + name
            reply = run(folder, request)
            target = dict(status="complete", sha256=digest(text), focus=name,
                          checked={name: checked[name]}, unknown={})
            assert reply == compact(target)
            for enc, tokenizer in encoders.items():
                fields = ["cat sample.nova", text, CMD, full, packed, request, reply]
                costs = [len(tokenizer.encode_ordinary(s)) for s in fields]
                yield dict(path=path, name=name, encoding=enc, source=digest(text),
                           plain_sha=digest(plain), full_sha=digest(full),
                           packed_sha=digest(packed), answer_sha=digest(reply),
                           **dict(zip(COSTS, costs, strict=True)))


def bound(prices, total):
    for i, cost in enumerate(prices):
        total -= cost
        if total <= 0:
            return i
    return len(prices)


def summary(rows):
    files = manifest()
    assert len(rows) == 282 * len(ENCODINGS)
    for enc in ENCODINGS:
        print(enc)
        totals = []
        for record in files:
            path = record["path"]
            group = [r for r in rows if r["path"] == path and r["encoding"] == enc]
            n = int(record["functions"])
            assert len(group) == len({r["name"] for r in group}) == n
            if not n:
                print("empty", path)
                continue
            assert len({tuple(r[k] for k in COSTS[:5]) for r in group}) == 1
            base = group[0]
            raw = int(base["cmd"]) + int(base["full"])
            total = int(base["cmd"]) + int(base["packed"])
            read = int(base["cat"]) + int(base["input"])
            prices = sorted(int(r["request"]) + int(r["answer"]) for r in group)
            low = bound(reversed(prices), total)
            high = bound(prices, total)
            pairs = [a + b < total for a, b in combinations(prices, 2)]
            if pairs:
                assert (low >= 2) == all(pairs) and (high >= 2) == any(pairs)
            ratios = [v / total for v in prices]
            print("file", path, n, low, high, sum(pairs), len(pairs),
                  min(prices), max(prices), total, raw, read)
            totals.append((n, ratios, pairs, prices, total, raw, read))
        print("range files targets cheaper median file_median pair_wins pairs all any",
              "raw_wins read_wins raw_ratio max_ratio sum_query sum_compact")
        for a, b in ((1, 1), (2, 2), (3, 7), (8, 282), (2, 282), (1, 282)):
            sub = [v for v in totals if a <= v[0] <= b]
            ratios = [x for v in sub for x in v[1]]
            pairs = [x for v in sub for x in v[2]]
            print(f"{a}-{b}", len(sub), len(ratios), sum(x < 1 for x in ratios),
                  median(ratios), median(median(v[1]) for v in sub), sum(pairs), len(pairs),
                  sum(bool(v[2]) and all(v[2]) for v in sub), sum(any(v[2]) for v in sub),
                  sum(x < v[5] for v in sub for x in v[3]),
                  sum(x < v[6] for v in sub for x in v[3]),
                  median(x / v[5] for v in sub for x in v[3]), max(ratios),
                  sum(sum(v[3]) for v in sub), sum(v[0] * v[4] for v in sub))


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", action="store_true")
    args = opt.parse_args()
    if args.new or args.match:
        with tempfile.TemporaryDirectory() as work:
            rows = list(measure(Path(work)))
        out = StringIO()
        writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        if args.new:
            with args.new.open("xb") as f:
                f.write(out.getvalue().encode())
        else:
            assert SAVE.read_bytes() == out.getvalue().encode()
    else:
        with SAVE.open() as f:
            rows = list(csv.DictReader(f))
    summary(rows)


if __name__ == "__main__":
    main()
