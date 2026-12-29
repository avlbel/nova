"""Build the 32 combinations of the temporary array profile on the current B4."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from array_build import TAGS, TOOLS, build
from loan_kits import manifest
from receiver_stage import HERE, baseline as original, stage


def baseline(kits):
    refs = json.loads((HERE / "loan-install/matrix.json").read_text())
    for tag in TAGS:
        files = manifest(kits / tag)
        [ref] = [r for r in refs if r["tag"] == tag
                 and r["options"] == ["--array-shrink", "--with-series"]]
        assert ref["manifest"] == files["SHA256SUMS"] and ref["emit"] == files["emit"]


def run(kits, root, jobs, *, unchanged=False, historical=False):
    baseline(kits)
    root.mkdir()
    with TemporaryDirectory() as work:
        tmp = Path(work)
        assert not (historical and unchanged)
        transform = original if historical else stage
        staged = HERE if unchanged else transform(tmp / "private tree")
        tools = tmp / "bin"
        tools.mkdir()
        for name in TOOLS.split():
            (tools / name).symlink_to(shutil.which(name))
        env = dict(PATH=str(tools), LC_ALL="C")

        def emit(tag):
            return build(kits, staged, root, env, tag, installed_shrink=True)

        with ThreadPoolExecutor(jobs) as pool:
            result = dict(zip(TAGS, pool.map(emit, TAGS), strict=True))
    for profile in ("owner", "counter"):
        left = result[profile + "-gcc"]
        right = result[profile + "-clang"]
        for key in left:
            for name in ("check.nova", "generator.nova", "check.c", "generator.c"):
                assert left[key][name] == right[key][name]
    assert not list(root.glob(".nova-b4.*"))
    return result


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("kits", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--base", action="store_true", help="rebuild the unmodified matrix")
    p.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    data = run(args.kits.resolve(), args.out.resolve(), args.jobs, historical=args.base)
    print(json.dumps(data, sort_keys=True, indent=1))
