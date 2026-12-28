"""Check admission and complete C on a fixed set of Nova sources across kits."""
from argparse import ArgumentParser
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from series_reply import project

BASE = "8f308e73aca5901fa4474157d26d6c111a52604f"


def run(program, data, *args):
    p = sp.run([program, *args], capture_output=True, timeout=15, input=data)
    assert p.returncode in (0, 2)
    return p.returncode, p.stdout, p.stderr


def replay(kits, root):
    git = ["git", "-C", Path(__file__).resolve().parents[2]]
    names = sp.check_output([*git, "ls-tree", "-rz", "--name-only", BASE]).decode().split("\0")
    paths = [root / name for name in names if name.endswith(".nova")]
    assert len(paths) == 143
    rows = {}
    for path in paths:
        raw = sp.check_output([*git, "show", BASE + ":" + path.relative_to(root).as_posix()])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        checks = [run(kit / "check", raw) for kit in kits]
        emits = [run(kit / "emit", raw, "--diagnostics=json", "4194560") for kit in kits]
        assert len(set(checks)) == len(set(emits)) == 1, path
        status, out, err = checks[0]
        assert out == b"" and status == emits[0][0] and err == emits[0][2], path
        assert bool(emits[0][1]) != bool(status) == bool(err)
        rows[path] = status, err
    print("accepted", sum(status == 0 for status, _ in rows.values()), "of", len(rows))
    if not any((kit / "check-series").exists() for kit in kits):
        return
    groups = 0
    for seq in paths, paths[::-1]:
        for width in (1, 2, 7, 15, 16):
            for i in range(0, len(seq), width):
                group = seq[i:i + width]
                wanted = project([rows[p] for p in group])
                for kit in kits:
                    assert run(kit / "check-series", b"", *group) == (0, wanted, b""), group
                groups += 1
    print(groups, "groups per kit")


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("kits", type=Path, nargs="+")
    args = parser.parse_args()
    if not __debug__ or len(set(k.resolve(strict=True) for k in args.kits)) < 2:
        parser.error("keep assertions, compare at least two kits of one profile")
    with TemporaryDirectory() as work:
        replay(args.kits, Path(work))
