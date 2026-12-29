"""Private subprocess entry point for the Queue syntax experiment."""
from pathlib import Path
import sys
import os

retry = Path(os.environ.get("NOVA_RETRY_ROOT", Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(retry.parents[1]))
from variant import build

if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        raise SystemExit("usage: emit.py base|elseif source.nova library.c")
    _, mode, source, output = sys.argv
    Path(output).write_text(build(Path(source).read_text(), mode))
