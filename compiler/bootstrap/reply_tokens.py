"""Visible commands and replies, separately tokenized. No price per edit."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
import shlex
import tempfile

import tiktoken

import reply_check as c


def run(before, after):
    print("tiktoken", tiktoken.__version__)
    codecs = [tiktoken.get_encoding(k) for k in ("o200k_base", "cl100k_base")]
    all_counts = {enc.name: Counter() for enc in codecs}

    def measure(group, names, partial=False):
        totals = {enc.name: Counter() for enc in codecs}

        def add(key, *parts):
            for enc in codecs:
                totals[enc.name][key] += sum(len(enc.encode_ordinary(s)) for s in parts)

        def charge(key, p, args):
            add(key + "_cmd", shlex.join(["python3", "-S", *args]))
            add(key + "_out", p.stdout.decode(), p.stderr.decode())

        for start in range(0, len(names), 8):
            chunk = names[start:start + 8]
            rows = []
            for name in chunk:
                flags = ("--partial",) if partial else ()
                a, p, args = c.direct(before, name, flags)
                b, q, compact = c.direct(after, name, flags, True)
                assert a == b
                charge("plain", p, args)
                charge("direct", q, compact)
                rows.append(a)
                if not partial:
                    # Control for the response envelope, without a second
                    # process. Include paths in both the command and reply.
                    obj = dict(a, stdout=json.loads(q.stdout) if q.stdout else None,
                               stderr=json.loads(q.stderr) if q.stderr else None)
                    line = json.dumps(obj, separators=(",", ":")) + "\n"
                    assert c.decode(line.encode(), True) == [a]
                    add("wrapped_out", line)
            if not partial:
                for key, folder, nested in (("batch", before, False), ("objects", after, True)):
                    got, p, args = c.packet(folder, chunk, nested)
                    assert got == rows
                    charge(key, p, args)
        for enc in codecs:
            t = totals[enc.name]
            print(group, enc.name, json.dumps(t, sort_keys=True), flush=True)
            if not partial:
                all_counts[enc.name].update(t)
    groups = c.groups()
    for group, names in groups.items():
        measure(group, names)
    measure("partial", groups["errors"][::4], True)
    for codec, t in all_counts.items():
        print("all", codec, json.dumps(t, sort_keys=True))
        for key, reference in (("direct", "plain"), ("objects", "batch")):
            new = t[key + "_cmd"] + t[key + "_out"]
            old = t[reference + "_cmd"] + t[reference + "_out"]
            print(key, codec, old, new, f"{100 * (1 - new / old):.3f}", "pass", 100 * new <= 85 * old)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--lab", type=Path)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        run(*c.install(Path(work), args.lab))
