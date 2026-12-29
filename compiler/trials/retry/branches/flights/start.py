"""Launch a single session. Place this launcher next to the session logs."""
from pathlib import Path
import sys
from time import monotonic_ns

t = monotonic_ns()
base = Path(__file__).resolve().parent
sys.path.insert(0, str(base / "source/compiler/trials/retry/branches/flights"))
from experiment import assigned, desk

if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    key = sys.argv[1]
    with assigned(key):
        desk.terminal(base, key, sys.argv[2:], t)
