"""Mutation controls on private copies. No timed runs and no writes to the archive."""
from array import array
from pathlib import Path
import json
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

import usize_time as t
import usize_compact as u
from versus_c.calls.measure import write


def wrong_results(tmp):
    # All mutations, including the two guards, stay inside the host allocation.
    fixes = {
        "prefix": ("return finish(a,write);", "p[0]++; return finish(a,write);"),
        "tail": ("return finish(a,write);", "p[n-1]++; return finish(a,write);"),
        "left": ("return finish(a,write);", "p[-1]++; return finish(a,write);"),
        "right": ("return finish(a,write);", "p[n]++; return finish(a,write);"),
        "length": ("a->len=write;", "a->len=write+1;"),
        "top": ("f.stack->top=f.mark+write;", "f.stack->top=f.mark+write+1;"),
        "descriptor": ("return write;", "a->frame.level++; return write;"),
        "result": ("return write;", "return write+1;"),
    }
    source = u.source("c")
    (tmp / "host.c").write_bytes(u.DRIVER)
    for cc in ("gcc", "clang"):
        for name, changes in {"normal": (), **fixes}.items():
            text = u.change(source, *changes) if changes else source
            (tmp / "work.c").write_text(text)
            sp.run([cc, "-O2", "-std=c11", "host.c", "work.c", "-o", "app"],
                   cwd=tmp, check=True, timeout=30)
            p = u.untimed(tmp / "app", array("Q", [0, 5, 0, 9]), 2, "check")
            assert not p.stderr
            if changes:
                assert p.returncode == 6 and not p.stdout, (name, p)
            else:
                assert p.returncode == 0 and p.stdout
        print(cc, "detected", len(fixes), "damaged C results")


def wrong_archive(tmp, archive):
    study = t.read_study(archive)
    study.replay(archive)
    fixes = [
        ("inputs.csv", "outputs", "bad"), ("builds.csv", "source", "a" * 64),
        ("builds.csv", "binary", "b" * 64), ("timing.csv", "ns_b", "0"),
        ("timing.csv", "position", "9"), ("timing.csv", "flip", "x"),
    ]
    for index, (name, key, changed) in enumerate(fixes):
        folder = tmp / str(index)
        folder.mkdir()
        for f in t.FILES:
            if f != name:
                shutil.copyfile(archive / f, folder / f)
        rows = t.runtime.read(archive / name)
        assert rows[0][key] != changed
        rows[0][key] = changed
        write(folder / name, rows)
        (folder / "SHA256SUMS").write_text(t.manifest(folder))
        try:
            study.replay(folder)
        except AssertionError:
            print("rejected", name, key)
        else:
            raise AssertionError((name, key))
    ids = json.loads((archive / "env.json").read_text())["kits"]
    try:
        t.check_kits(dict(zip(t.B4, (ids[k] for k in reversed(t.B4)), strict=True)))
    except AssertionError:
        print("rejected reversed kits")
    else:
        raise AssertionError("accepted wrong bootstrap profile")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    with TemporaryDirectory() as work:
        wrong_results(Path(work))
        wrong_archive(Path(work), t.ROOTS[0])
