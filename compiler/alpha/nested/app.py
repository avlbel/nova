"""Apply the A15 checks unchanged to the two-projection version of A14."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from audit import expanded
from exercise import exercise


def direct():
    return next(src for name, src, _ in expanded() if name == "two-projections")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        raise SystemExit("python3 -BS app.py NOVA NOVA_STREAM CHAIN_GCC CHAIN_CLANG")
    cli, stream, *kits = (Path(p).absolute() for p in sys.argv[1:])
    with TemporaryDirectory() as work:
        exercise(cli, stream, kits, Path(work), direct())
