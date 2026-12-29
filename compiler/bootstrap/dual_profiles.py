"""Reproduce the failed shared collector, then check the scoped one."""
from argparse import ArgumentParser
import json
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory

from dual_order import digest, manifests
from dual_stage import HERE, baseline, stage


def sizes(folder, dest):
    dest.mkdir()
    return sp.check_output(["bash", "loan_sizes.sh", folder, dest], cwd=HERE, timeout=30)


def collect(root, kit):
    original = baseline(root/"base")
    current = stage(root/"private")
    previous = current.parent/"shared"
    shutil.copytree(current, previous)
    # Before isolation the transformed file was also used by base/discard.
    (previous/"owner-locals.input").replace(previous/"locals.nova")
    shutil.copyfile(original/"owner_sources.sh", previous/"owner_sources.sh")
    a, b, c = root/"installed", root/"prior", root/"now"
    before, broken, after = [sizes(path, dest) for path,dest in
                             ((original,a), (previous,b), (current,c))]
    assert before.splitlines()[:2] == after.splitlines()[:2]
    assert broken.splitlines()[2:] == after.splitlines()[2:]
    for name in ("owner","counter"):
        for leaf in ("check.nova","generator.nova"):
            assert (b/name/leaf).read_bytes() == (c/name/leaf).read_bytes()
    for name in ("base","discard"):
        for file in sorted((a/name).iterdir()):
            raw = file.read_bytes()
            assert (c/name/file.name).read_bytes() == raw
            if file.name not in ("check.nova","generator.nova"):
                continue
            assert b"dual_site(" not in raw
            assert b"dual_site(" in (b/name/file.name).read_bytes()
            print(name, file.name, len(raw), digest(raw))
            if kit is None:
                continue
            bodies = []
            for folder in (a,b,c):
                p = sp.run([kit/"emit","--diagnostics=json"], input=(folder/name/file.name).read_bytes(),
                           capture_output=True, timeout=30)
                if folder == b:
                    assert (p.returncode, p.stdout) == (2, b"")
                    assert json.loads(p.stderr) == dict(code="B4_PROFILE", reason="body",
                                                      pos="1602:4", span=[58944,58954])
                else:
                    assert (p.returncode, p.stderr) == (0,b"") and p.stdout
                    bodies.append(p.stdout)
            assert len(bodies) == 2 and bodies[0] == bodies[1]
            print("  retained C", len(bodies[0]), digest(bodies[0]))
    print("profile installed, prior, scoped")
    for rows in zip(*[x.splitlines() for x in (before,broken,after)], strict=True):
        print(*(r.decode() for r in rows), sep=" | ")


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--kits", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    kit = None
    if args.kits:
        kit = args.kits.resolve()/"B/owner-gcc"
        assert digest((kit/"emit").read_bytes()) == manifests(None)["B/owner-gcc"]["emit"]
    with TemporaryDirectory() as work:
        collect(Path(work), kit)
