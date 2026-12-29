"""Rebuild B from the eight trusted A kits. Keep generated binaries outside Git."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from array_build import build
from loan_kits import manifest
from series_install import HERE, TAGS, TOOLS


def run(plain, shrink, root, jobs):
    previous = json.loads((HERE / "loan-action/kits.json").read_text())
    known = {(r["tag"], r["shrink"]): r for r in previous}
    roots = {"B-plain": plain, "B": shrink}
    tasks = list(product(roots, TAGS))
    assert len(previous) == len(known) == len(tasks) == 8

    def verify():
        for label, tag in tasks:
            assert manifest(roots[label] / tag) == known[tag, label == "B"]["a"]

    def issue(pair):
        label, tag = pair
        change = label == "B"
        path = root / label
        data = build(roots[label], HERE, path, env, tag, installed_shrink=change)
        assert manifest(path / tag) == known[tag, change]["b"]
        print(label, tag, len(data), file=sys.stderr, flush=True)
        return data

    verify()
    for label in roots:
        (root / label).mkdir()
    with TemporaryDirectory() as work:
        tools = Path(work)
        for name in [*TOOLS.split(), "ln"]:
            (tools / name).symlink_to(shutil.which(name))
        env = dict(PATH=str(tools), LC_ALL="C")
        assert not any(shutil.which(t, path=env["PATH"]) for t in ("git", "python3", "python"))
        with ThreadPoolExecutor(jobs) as pool:
            rows = dict(zip(tasks, pool.map(issue, tasks), strict=True))
    verify()
    result = {}
    for label in roots:
        assert len(list((root / label).iterdir())) == 32
        result[label] = {tag: rows[label, tag] for tag in TAGS}
        for profile in ("owner", "counter"):
            a, b = [rows[label, profile + "-" + cc] for cc in ("gcc", "clang")]
            for key, data in a.items():
                for name in data:
                    if name.endswith((".nova", ".c")):
                        assert data[name] == b[key][name]
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("plain", type=Path)
    p.add_argument("shrink", type=Path)
    p.add_argument("trial", type=Path, help="existing output directory for new B and B-plain kits")
    p.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    run(args.plain.resolve(), args.shrink.resolve(), args.trial.resolve(), args.jobs)
