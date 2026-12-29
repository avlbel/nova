"""Rebuild 64 B4 kits from #402 and report the input and output hashes for each."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from array_build import build
from dual_check import FAMILIES, MODES, matrices
from loan_kits import manifest
from pair_bound import bounded
from pair_stage import known
from series_install import HERE, TAGS, TOOLS, digest
from series_replay import batch

SEEDS = {"B": "A", "B-plain": "A-plain"}
DEFAULT = "e0c0p0"


def references(kits):
    rows = json.loads((HERE/"pair-results/bounded.json").read_bytes())
    refs = {}
    for row in rows:
        tag, shrink = row["tag"], row["shrink"]
        assert tag in TAGS and type(shrink) is bool
        family = "B" if shrink else "B-plain"
        assert (family, tag) not in refs
        old = manifest(kits/SEEDS[family]/tag)
        new = manifest(kits/family/tag)
        assert old == row["old"] == known(shrink, tag), (family, tag, "seed")
        assert new == row["new"], (family, tag, "candidate")
        assert all(old[f] == new[f] for f in ("prefix.h", "c11.sh"))
        refs[family, tag] = new
    assert set(refs) == set(product(FAMILIES, TAGS))
    return refs


@lru_cache(maxsize=1)
def cases():
    lines = (HERE/"pair-results/diagnostics.jsonl").read_bytes().splitlines()
    archived = {r["name"]: r for r in map(json.loads, lines[1:])}
    paths = sorted((HERE/"pair-cases").glob("*.txt"))
    assert len(paths) == 14
    expected = []
    for path in paths:
        row = archived[path.stem]
        assert row["source"] == digest(path)
        err = row["after"]
        expected.append(dict(status=0 if err is None else 2, error=err))
    return paths, expected


def issue(kits, source, root, env, family, tag, expected):
    # array_build replays the self-inputs, checks the 128 KiB limit and
    # verifies which files may change when each phase is split or packed.
    folder = root/family/tag
    folder.mkdir(parents=True)
    paths, replies = cases()
    modes = build(kits/SEEDS[family], source, folder, env, tag, installed_shrink=family == "B")
    assert modes.keys() == set(MODES)
    for mode, record in modes.items():
        old = folder/(tag if mode == DEFAULT else tag + "-" + mode)
        dest = folder/mode/"kit"
        dest.parent.mkdir()
        old.rename(dest)
        actual = manifest(dest)
        assert actual == {k: record[k][1] for k in actual}, dest
        if mode == DEFAULT:
            assert actual == expected, dest
        lines = batch([dest/"check-series"], dest, paths, brief=True)
        assert list(map(json.loads, lines)) == replies, dest
    assert {p.name for p in folder.iterdir()} == set(MODES)
    return modes


def run(kits, dest, jobs, *, installed=False):
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    refs = references(kits)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        work = Path(tmp)
        source = HERE if installed else bounded(work/"private")
        tools = work/"bin"
        tools.mkdir()
        for name in TOOLS.split():
            path = shutil.which(name)
            if not path:
                raise FileNotFoundError(name)
            (tools/name).symlink_to(path)
        env = dict(PATH=str(tools), LC_ALL="C")
        root = work/"matrix"
        result = {family: {} for family in FAMILIES}
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            pending = {key: pool.submit(issue, kits, source, root, env, *key, expected)
                       for key, expected in refs.items()}
            for (family, tag), future in pending.items():
                result[family][tag] = future.result()
        # Reuse the archived matrix checks, including GCC/Clang agreement on C
        # and both Nova inputs. Only the six kit files per mode survive.
        for family, name in FAMILIES.items():
            (work/name).write_text(json.dumps(result[family]))
        assert matrices(work)[1] == result
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        root.rename(dest)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kits", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--installed", action="store_true", help="use the installed source collectors")
    args = parser.parse_args()
    if not __debug__ or args.jobs < 1:
        parser.error("keep assertions and specify a positive job count")
    report = run(args.kits.resolve(strict=True), args.dest.absolute(), args.jobs, installed=args.installed)
    print(json.dumps(report, sort_keys=True, indent=1))
