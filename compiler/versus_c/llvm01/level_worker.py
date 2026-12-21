"""Run nova01's object CLI with a research-only replacement for backend.lower."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import nova01
from llvm_backend01 import backend
from versus_c.llvm01 import levels


def main():
    mode = sys.argv.pop(1)
    with levels.profiles() as p:

        def lower(source, *, library=False, capacity=None):
            assert library and capacity is None
            return p.lower(source, mode), None

        backend.lower = lower
        return nova01.main()


if __name__ == "__main__":
    sys.exit(main())
