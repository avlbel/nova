"""Token-start coordinates in two leading-indent views of one immutable answer."""

from argparse import ArgumentParser
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

import play
import tasks
from syntax01 import Node

HERE = Path(__file__).parent


class Sites:
    def __init__(self, source, view):
        self.source = source
        self.view = view
        before = source.splitlines(keepends=True)
        after = view.splitlines(keepends=True)
        if [s.lstrip(" \t") for s in before] != [s.lstrip(" \t") for s in after]:
            raise ValueError("not a leading-indent view")
        self.table = {}
        for (x, a), (y, b) in zip(
            play.Parser(source).items, play.Parser(view).items, strict=True
        ):
            if x != y or b in self.table:
                raise ValueError("incompatible tokens")
            self.table[b] = a

    def original(self, source, view, location):
        if source != self.source or view != self.view:
            raise ValueError("stale reply")
        if location not in self.table:
            raise ValueError("not a token start")
        return self.table[location]


def controls():
    a = 'fn f() {\r\n\t  let x = "я🙂"\r\n\t  return x\r\n}\r\n'
    b = a.replace("\t  ", "")
    sites = Sites(a, b)
    assert sites.original(a, b, "2:1") == "2:4"
    assert sites.original(a, b, "2:13") == "2:16"
    assert sites.original(a, b, "EOF") == "EOF"
    for src, view, pos in [(a, b, "2:2"), (a + " ", b, "2:1"), (a, b + " ", "2:1")]:
        try:
            sites.original(src, view, pos)
        except ValueError:
            continue
        raise AssertionError("incorrect coordinate accepted")
    for v in (
        b.replace("return", "let"),
        b + "\n",
        b.replace("x =", "x  ="),
        b.replace("я", "а"),
    ):
        try:
            Sites(a, v)
        except ValueError:
            continue
        raise AssertionError("different source accepted")


def identifiers(x):
    if isinstance(x, Node):
        if x.op == "id":
            yield x.pos, x.args[0]
        yield from identifiers(x.args)
    elif isinstance(x, (tuple, list)):
        for y in x:
            yield from identifiers(y)


def mutants(text):
    p = play.Parser(text).parse()
    words = {x for x, _ in p.items}
    lines = text.splitlines(keepends=True)
    for pos, name in sorted(set(identifiers(p.functions["apply"][3]))):
        y, x = (int(s) - 1 for s in pos.split(":"))
        row = lines[y]
        replacement = "Q" * len(name)
        assert replacement not in words and row[x : x + len(name)] == name
        new = row[:x] + replacement + row[x + len(name) :]
        yield pos, "".join([*lines[:y], new, *lines[y + 1 :]])


def diagnose(cli, source):
    response = sp.run(
        [
            sys.executable,
            "-S",
            cli,
            "--library",
            "--check",
            "--diagnostics",
            "json",
            source,
        ],
        capture_output=True,
        timeout=10,
    )
    assert response.returncode == 1 and not response.stdout
    result = json.loads(response.stderr)
    assert result["source"] == str(source) and result["code"] == "E_TYPE", result
    del result["source"]
    return result


def compare(cli, folder):
    rows = json.loads((HERE / "sessions.json").read_text())
    stats = Counter()
    digest = hashlib.sha256()
    file = folder / "answer.nova"

    def emit(source):
        file.write_text(source)
        return sp.check_output(
            [sys.executable, "-S", cli, "--library", "--emit-c", file],
            timeout=15,
            text=True,
        )

    for k, (_, _, style) in tasks.seats().items():
        body = rows[k][-1]["body"]
        shown = tasks.layout(body, style)
        original = emit(body)
        other = emit(shown)
        sites = Sites(body, shown)

        def translate(m):
            # Only these scalar cases. No string literal is allowed in the task.
            loc = m[1]
            return '"' + sites.original(body, shown, loc) + '"'

        assert re.sub(r'"(\d+:\d+)"', translate, other) == original
        stats["c_changed"] += int(original != other)
        for pos, source in mutants(body):
            view = tasks.layout(source, style)
            sites = Sites(source, view)
            file.write_text(source)
            first = diagnose(cli, file)
            file.write_text(view)
            second = diagnose(cli, file)
            assert first["pos"] == pos and not second["related"], (
                k,
                pos,
                first,
                second,
            )
            stats["trials"] += 1
            stats["changed"] += int(first["pos"] != second["pos"])
            stats[style] += 1
            digest.update(
                json.dumps([k, pos, first, second], sort_keys=True).encode() + b"\n"
            )
            second["pos"] = sites.original(source, view, second["pos"])
            assert first == second
        print(k, dict(stats), digest.hexdigest(), flush=True)
    return stats, digest.hexdigest()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--compiler", type=Path, action="append", default=[])
    args = opt.parse_args()
    controls()
    with tempfile.TemporaryDirectory() as work:
        result = None
        for cli in args.compiler or [play.COMP / "nova01.py"]:
            current = compare(cli, Path(work))
            assert result is None or current == result
            result = current
