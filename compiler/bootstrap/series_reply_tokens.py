"""Count actual B4 commands and responses, with a reversible short alternative."""

from argparse import ArgumentParser
from collections import Counter
from pathlib import Path
import shlex
import subprocess as sp
import tempfile

import tiktoken

from series_cost import documents, native_time
from series_reply import corpus, encoded, expand, negatives, project

CODECS = ("o200k_base", "cl100k_base")


def run(root, kit, batch, brief=None):
    assert tiktoken.__version__ == "0.14.0"
    codecs = [tiktoken.get_encoding(k) for k in CODECS]
    print("tiktoken", tiktoken.__version__, "negatives", negatives())
    names = corpus(root)
    cache = {}

    def single(name):
        if name not in cache:
            raw = (root / name).read_bytes()
            p = sp.run([kit / "check"], cwd=root, input=raw, capture_output=True, timeout=30)
            assert p.returncode in (0, 2) and not p.stdout and bool(p.returncode) == bool(p.stderr)
            if p.stderr:
                native_time.dc.decode(raw, p.stderr)
            cache[name] = (p.returncode, p.stderr)
        return cache[name]

    def packet(paths, rows):
        p = sp.run([batch, *paths], cwd=root, capture_output=True, timeout=30)
        assert not p.stderr and p.stdout == b"".join(encoded(*row) for row in rows)
        short = project(rows)
        assert expand(short, len(paths), p.returncode) == p.stdout
        if brief:
            q = sp.run([brief, *paths], cwd=root, capture_output=True, timeout=30)
            assert (q.returncode, q.stdout, q.stderr) == (p.returncode, short, b"")
        return p.stdout, short

    def study(group, names, n):
        counts = {enc.name: Counter() for enc in codecs}

        def charge(key, raw):
            for enc in codecs:
                counts[enc.name][key] += len(enc.encode_ordinary(raw))

        for start in range(0, len(names), n):
            paths = names[start:start+n]
            rows = [single(x) for x in paths]
            full, short = packet(paths, rows)
            for path, (_, err) in zip(paths, rows, strict=True):
                charge("one", "./check < " + shlex.quote(path))
                charge("err", err.decode())
            charge("cmd", shlex.join(["./check-series", *paths]))
            charge("full", full.decode())
            charge("short", short.decode())
        passed = True
        for codec, c in counts.items():
            one = c["one"] + c["err"]
            old = c["cmd"] + c["full"]
            new = c["cmd"] + c["short"]
            print(group, n, len(names), (len(names)+n-1)//n, codec,
                  *(c[k] for k in ("one", "err", "cmd", "full", "short")),
                  one, old, new, f"{new/one:.5f}", f"{new/old:.5f}")
            if group == "all":
                passed &= new * 100 <= old * 85 and new < one
            elif group == "errors":
                passed &= new <= one
        return passed

    good = [p for p in names if single(p)[0] == 0]
    bad = [p for p in names if single(p)[0] == 2]
    print("files", len(names), "accepted", len(good), "rejected", len(bad))
    print("group n files calls codec one err cmd full short total_one total_full total_short short/one short/full")
    passed = True
    pairs = list(zip(good, bad))
    groups = {"all": names, "accepted": good, "errors": bad,
              "ab": [x for a, b in pairs for x in (a, b)],
              "ba": [x for a, b in pairs for x in (b, a)]}
    for group, files in groups.items():
        for n in (1, 2, 4, 8, 16):
            ok = study(group, files, n)
            if n == 16:
                passed &= ok
    for key, items in documents().items():
        paths = []
        for i, (raw, expected) in enumerate(items):
            name = f"{key}-{i}.nova"
            (root / name).write_bytes(raw)
            assert single(name)[0] == expected
            paths.append(name)
        study(key, paths, len(paths))
    paths = ["-", "путь с пробелами", "a'b", "-", "путь с пробелами"]
    for path in paths:
        (root / path).write_text("fn f(){}")
    study("names", paths, len(paths))
    packet(["-", "absent", "-"], [(0, b""), (1, b""), (0, b"")])
    print("gate", passed)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kit", type=Path)
    opt.add_argument("batch", type=Path)
    opt.add_argument("--brief", type=Path)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), args.kit.resolve(), args.batch.resolve(), args.brief and args.brief.resolve())
