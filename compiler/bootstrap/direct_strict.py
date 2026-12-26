"""Test whether a B4 program still needs fallback lookups, with and without IR."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import batched
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import copy_fields
import direct_cli
import direct_fields
import direct_sites
import emit_check
import snapshot_ref

HERE = Path(__file__).resolve().parent
BASE = HERE / "bind_child.py"
PROBE = (HERE / "direct_strict_child.py").read_text()


def execute(folder, cases, stock=False):
    command = [sys.executable, "-S", "-c"]
    command += [BASE.read_text(), "normal"] if stock else [PROBE, str(BASE)]
    data = "".join(json.dumps([s, name == "remove"]) + "\n" for name, s in cases)
    run = sp.run(command, cwd=folder, input=data, text=True, capture_output=True, timeout=240)
    assert not run.returncode and not run.stderr, (folder.name, run.stderr[-1200:])
    return [json.loads(row) for row in run.stdout.splitlines()]


def inputs(smoke):
    for name, body in (
        ("remove", "let x=make()\nreturn x.n"),
        ("second", "let x=make()\nlet y=x\nlet z=y\nreturn z.n"),
        ("mutable", "var x=make()\nvar y=x\nreturn y.n"),
        ("earlier", "ghost()\nvar x=make()\nvar y=x\nreturn y.n"),
    ):
        yield name, direct_fields.HEAD + "fn f()->i32{" + body + "}"
    yield "both", direct_fields.TWO
    if smoke:
        return
    yield "generator", emit_check.program()
    yield "prior", direct_cli.study.previous.module()
    yield "current", direct_cli.module()
    yield from direct_sites.modules()
    for path, text in snapshot_ref.files(copy_fields.BASE, 125):
        yield "file/" + path, text


def compare(name, expected, before, after, ir, files):
    assert before[0] == after[0] == expected, (name, ir, expected, before[0], after[0])
    old, new = before[1], after[1]
    for a, b in zip(old, new, strict=True):
        assert a[:-1] == b[:-1] and a[-1] in (0, b[-1]), (name, ir, a, b)
    if name.startswith("file/"):
        files[expected[0]] += 1
        if expected[0] == "ok":
            files["requests"] += len(new)
            files["nonempty"] += bool(new)
            files["blocked"] += bool(after[2])
        return
    if name == "earlier":
        assert expected[0] == "E_UNKNOWN" and not new and not after[2]
    elif name in ("remove", "second", "mutable"):
        assert expected[0] == "ok" and before[2] and after[2]
    elif name == "both":
        assert expected[0] == "ok" and before[2] and not after[2]
    elif ir == "direct" and name in direct_sites.KNOWN:
        assert expected[0] == "ok" and not after[2]
        assert bool(before[2]) == bool(sum(direct_sites.KNOWN[name][2:]))
    first = after[2][:4] if after[2] else "-"
    print(name, ir, expected[0], len(new), sum(not e[-1] for e in old),
          sum(not e[-1] for e in new), int(bool(before[2])), int(bool(after[2])), first, flush=True)


def check(root, smoke):
    study = direct_cli.study
    builds = []
    for profile in (study.control, study.candidate):
        folders = []
        for cc in ("gcc",) if smoke else ("gcc", "clang"):
            folder = root / (profile.__name__ + cc)
            profile.build(folder, cc)
            folders.append(folder)
        builds.append(folders)
    digest = sha256()
    files = {"direct": Counter(), "ir": Counter()}
    for batch in batched(inputs(smoke), 4):
        oracle = execute(HERE.parent, batch, True)
        runs = []
        for folders in builds:
            rows = [execute(folder, batch) for folder in folders]
            assert all(data == rows[0] for data in rows)
            runs.append(rows[0])
        for (name, text), ref, prior, actual in zip(batch, oracle, *runs, strict=True):
            digest.update(json.dumps([name, text, ref, prior, actual]).encode())
            for mode, r, a, b in zip(files, ref, prior, actual, strict=True):
                compare(name, r, a, b, mode, files[mode])
    if not smoke:
        for mode, counts in files.items():
            assert counts["ok"] == 79
            print("files", mode, dict(sorted(counts.items())))
    print("verified", digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--smoke", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.smoke)
