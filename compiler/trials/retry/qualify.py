"""Check executables against the precomputed bytes. No performance samples."""
from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from forge import BASE, CHECK_ENV, OTHERS, build
from vectors import PARTS, REVISIONS, read


def judge(exe, task, block, folder):
    checks = {}
    for part in PARTS[task]:
        path, reply = read(folder, task, part, block)
        with path.open("rb") as f:
            p = sp.run([exe], stdin=f, capture_output=True, timeout=45, env=CHECK_ENV)
        if p.returncode or p.stderr:
            checks[part] = [p.returncode, p.stderr[:300].decode(errors="replace")]
        elif len(p.stdout) != len(reply)+8:
            checks[part] = "length"
        elif p.stdout[8:] != reply:
            checks[part] = "word " + str(next(i for i, (a,b) in enumerate(zip(p.stdout[8:], reply)) if a != b)//8)
        else:
            checks[part] = "ok"
    return checks


def qualify(folder, selected=()):
    for task in PARTS:
        for index, variant in enumerate(BASE[task] + OTHERS):
            if selected and variant not in selected:
                continue
            for b in REVISIONS:
                for san in ([False, True] if index < 3 or variant == "goose" else [False]):
                    with TemporaryDirectory() as work:
                        exe = Path(work) / "trial"
                        build(exe, task, b, variant, san=san)
                        checks = judge(exe, task, b, folder)
                        print(json.dumps([task, b, variant, san, checks]), flush=True)
                        assert set(checks.values()) == {"ok"}, checks


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("selected", nargs="*")
    if not __debug__:
        p.error("keep assertions")
    args = p.parse_args()
    qualify(args.folder, args.selected)
