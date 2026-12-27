"""Verify the installed snapshot profile against the measured files and series."""

from argparse import ArgumentParser
from collections import Counter
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

import emit_host
import guard_cases
import host
import install_check
import snapshot_cli
import snapshot_ref

FLAGS = ("places", "guards", "records", "calls", "views", "readers", "forward", "stores", "push")


def requests(root, folders, *, base=snapshot_cli.BASE, counts=None, extra=()):
    if counts is None:
        counts = {"ok": 79, "E_TYPE": 32, "E_UNKNOWN": 11, "E_SYNTAX": 2}
    for folder in folders.values():
        shutil.copyfile(snapshot_cli.HERE / "series.py", folder / "series.py")
    files = list(snapshot_ref.files(base, sum(counts.values())))
    for name, data in files:
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(data)
    paths = [name for name, _ in files]
    outside = "outside.nova"
    (root / outside).write_text(next(guard_cases.excluded()))
    for name, source, _ in extra:
        (root / name).write_text(source)
    for mode in ("check", "inspect", "inspect-json"):
        def code(row):
            nested = mode == "inspect-json"
            empty = None if nested else ""
            out, err = row["stdout"], row["stderr"]
            if not row["status"]:
                assert err == empty
                if mode == "check":
                    assert out == ""
                else:
                    # An input with no functions has a valid empty summary.
                    assert isinstance(out if nested else json.loads(out), dict)
                return "ok"
            assert row["status"] == 1 and out == empty
            return (err if nested else json.loads(err))["code"]

        actual = Counter()

        def run(key, names):
            cmd = [sys.executable, "-S", folders[key] / "series.py", mode, *names]
            p = sp.run(cmd, cwd=root, env=dict(os.environ, PYTHONHASHSEED="0"),
                       capture_output=True, timeout=120)
            assert not p.returncode and not p.stderr, (key, p.stderr[-500:])
            rows = [json.loads(r) for r in p.stdout.splitlines()]
            assert [r["source"] for r in rows] == names
            return rows, p.stdout

        def compare(names):
            rows, raw = run("python", names)
            for key in (*snapshot_cli.OLD, *snapshot_cli.NEW):
                assert run(key, names)[1] == raw, (key, mode, names)
            return rows

        for i in range(0, len(paths), 16):
            names = paths[i:i + 16]
            actual.update(code(row) for row in compare(names))
        assert actual == counts, actual
        print(mode, len(paths), dict(sorted(actual.items())), flush=True)
        # series.py accepts at most 16 paths, including the mirrored copy.
        for start in range(0, len(extra), 8):
            part = extra[start:start + 8]
            batch = [*part, *reversed(part)]
            names = [name for name, _, _ in batch]
            rows = compare(names)
            assert [code(row) for row in rows] == [c for _, _, c in batch]
            assert rows == rows[::-1]
            print(mode, "repeat", len(batch), flush=True)
        names = [*guard_cases.SIX, outside, *guard_cases.SIX]
        expected, _ = run("python", names)
        assert all(not row["status"] for i, row in enumerate(expected) if i != 6)
        for key in (*snapshot_cli.OLD, *snapshot_cli.NEW):
            rows, _ = run(key, names)
            assert rows[:6] == rows[7:] == expected[:6] == expected[7:]
            assert code(rows[6]) == "E_B4"
        print(mode, "six outside six", flush=True)


def check(root, exact):
    for flag in FLAGS:
        folder = root / flag
        try:
            emit_host.build(folder, snapshots=True, **{flag: True})
        except ValueError:
            assert not folder.exists()
        else:
            raise AssertionError(flag)
    print("conflicts", len(FLAGS), flush=True)
    ref = install_check.read("snapshot-results")["builds"]
    folders = {}
    for key in snapshot_cli.KEYS:
        folder = folders[key] = root / key
        if key == "python":
            host.build(folder, None)
        else:
            variant, cc = key.split("-")
            emit_host.build(folder, cc, guards=variant == "old", snapshots=variant == "new")
        same = install_check.verify(folder, ref[key])
        print(key, "all" if same else "except emit", flush=True)
        if exact:
            assert same
    requests(root, folders)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--exact", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.exact)
