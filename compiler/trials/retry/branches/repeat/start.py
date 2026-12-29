"""One participant's Queue terminal. The token after this filename selects a seat."""
from pathlib import Path
import sys
import time

start = time.monotonic_ns()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from replica import enter

if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    enter(sys.argv[1], sys.argv[2:], start)
