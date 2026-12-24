"""Cross-check every installed file with the preregistered experiments."""

from argparse import ArgumentParser
import json
from pathlib import Path
import tempfile

import emit_host
import host
import node_study
import series_run

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE / name / "host.json").read_text())


def verify(folder, expected):
    got = node_study.hashes(folder)
    assert got.keys() == expected.keys()
    # The generator embeds the paths of its C sources for assertions.
    # Check its generated C and the runner separately, compare emit itself
    # only in the original build directory.
    diff = {name for name in got if got[name] != expected[name]}
    assert diff <= {"emit"}, (folder.name, diff)
    return not diff


def check(root, exact):
    ref = read("guard-results")["builds"]
    series = read("series-results")
    assert set(ref) == {"python", "old-gcc", "old-clang", "new-gcc", "new-clang"}
    for key in ref:
        folder = root / key
        if key == "python":
            host.build(folder, None)
        else:
            profile, cc = key.split("-")
            emit_host.build(folder, cc, places=profile == "old", guards=profile == "new")
        same = verify(folder, ref[key])
        print("guard", key, "all" if same else "except emit", flush=True)
        if exact == "guard":
            assert same
        if key not in series_run.KEYS:
            continue
        file = folder / "series.py"
        file.write_bytes((HERE / file.name).read_bytes())
        accepted = series["builds"][key]["collect.py"]
        assert node_study.digest(file.read_bytes()) == accepted
        for peak in (False, True):
            series_run.scripts(folder, peak)
            table = series["memory"] if peak else series
            same = verify(folder, table["builds"][key])
            print("series", key, "rss" if peak else "time",
                  "all" if same else "except emit", flush=True)
            if exact == "series":
                assert same
            file.write_bytes((HERE / file.name).read_bytes())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--exact", choices=("guard", "series"))
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.exact)
