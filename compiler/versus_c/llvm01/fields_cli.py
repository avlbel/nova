"""Audit isolated, pinned object drivers without importing the research tree."""

import argparse
from collections import Counter
import os
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from diagnostic_check import corpus, s
from fields_guard import exercise, variants, sc, stage_cases, levels, isolate, probe
from versus_c.llvm01 import adjacent_fields as app, rise_cases

BASE = "f8176dfb6e212197b310171b92210a342e9e9099"
NEW = "46140c3b1eb606350080e58524cfe3d4f5c93e7f"
PAIRS = (("base", "base"), ("base", "plain"), ("plain", "neighbor"))
TASKS = ("adjacent", "rise", "rollback", "overlap", "refusal", "joined")


def cases():
    sources = stage_cases.sources()
    sources["joined"] = (
        sources["compact"] + "fn pick" + sources["adjacent"].split("fn work", 1)[1]
    )
    sources["rise"] = rise_cases.source("llvm")
    for kind in app.KINDS:
        sources[kind] = app.source(kind, "llvm")
    return {k: sources[k] for k in TASKS}


class Driver:
    def __init__(self, tmp, version):
        self.lib = sc.select(version)
        self.tmp = tmp
        self.env = dict(os.environ, PATH="", PYTHONHASHSEED="0")
        self.env.pop("PYTHONPATH", None)
        versions = dict(base=s.files(BASE), plain=s.files(NEW))
        self.trees = s.fingerprints(versions)
        dirs = s.install(tmp, versions)
        self.roots = {name: dirs[name, "warm"] for name in versions}
        self.roots["neighbor"] = self.roots["plain"]

    def invoke(self, text, mode):
        src, obj = self.tmp / "input.nova", self.tmp / "work.o"
        src.write_text(text)
        obj.write_bytes(b"keep")
        cmd = [
            sys.executable,
            "-S",
            self.roots[mode] / "nova01.py",
            src.name,
            "--library",
            "--backend",
            "llvm",
            "--object",
            "-o",
            obj.name,
            "--diagnostics=json",
        ]
        if mode == "neighbor":
            cmd.append("--llvm-neighbor")
        start = sc.now()
        p = sp.run(cmd, cwd=self.tmp, env=self.env, capture_output=True, timeout=30)
        elapsed = sc.now() - start
        assert (
            p.returncode in (0, 1) and not p.stdout and b"Traceback" not in p.stderr
        ), p
        data = obj.read_bytes()
        if p.returncode:
            assert data == b"keep" and p.stderr
        else:
            assert not p.stderr and data.startswith(b"\x7fELF")
        return (p.returncode, p.stderr, sc.digest(data)), elapsed


def guard(tmp, driver, version):
    def compiled(src, obj, text):
        for mode in ("plain", "neighbor"):
            result, _ = driver.invoke(text, mode)
            assert result[0] == 0 and sc.digest(obj.read_bytes()) == result[2]
            yield mode, "cc"

    for a, b, op, text in variants():
        exercise(tmp, text, a, b, op, compiled)


def audit(tmp, version, *, memory):
    d = Driver(tmp, version)
    counts = Counter()
    for name, _, text in corpus(True):
        results = [d.invoke(text, m)[0] for m in d.roots]
        assert results[0] == results[1] == results[2], name
        counts["fail" if results[0][0] else "ok"] += 1
    print("corpus", version, dict(counts), flush=True)
    with levels.profiles(isolate.profile()) as p:
        for a, b, op, text in variants():
            plain, new, trial = [d.invoke(text, m)[0] for m in d.roots]
            assert plain == new and plain[0] == trial[0] == 0
            assert (trial != plain) == (version == 19), (a, b, op)
            for mode, want in (("llvm", plain), ("solo", trial)):
                obj = tmp / "reference.o"
                probe.build.write_object(p.lower(text, mode), obj)
                assert sc.digest(obj.read_bytes()) == want[2]
    print("pairs", version, 12, flush=True)
    if memory:
        guard(tmp, d, version)


def archives(tmp):
    """Match the actual CLI to both controls on every accepted condition."""
    from field_matrix import KINDS, decode

    represented = {
        (1, 1, "!="): "wide_solo19",
        (1, 1, "<"): "wide_rise19",
        (0, 0, ">"): "fields_rollback19",
        (1, 0, ">"): "fields_overlap19",
    }
    represented.update({decode(k): f"matrix_{k}19" for k in KINDS})
    assert len(represented) == 12
    d = Driver(tmp, 19)
    for a, b, op, text in variants():
        folder = represented.pop((a, b, op))
        rows = sc.read(sc.HERE / folder / "builds.csv")
        for mode, base in (("plain", "llvm"), ("neighbor", "solo")):
            (rc, err, obj), _ = d.invoke(text, mode)
            assert not rc and not err
            archived = {(r["source"], r["obj"]) for r in rows if r["base"] == base}
            assert archived == {(sc.digest(text.encode()), obj)}, (folder, mode)
        print(folder, "matched", flush=True)
    assert not represented


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("keep assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archives", action="store_true")
    if parser.parse_args().archives:
        with TemporaryDirectory() as work:
            archives(Path(work))
        sys.exit(0)
    for version in (17, 19):
        with TemporaryDirectory() as work:
            audit(Path(work), version, memory=True)
