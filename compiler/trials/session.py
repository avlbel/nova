"""Run one command in a fresh or continuing local trial."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trials import play
from trials.audit import play as audit

if __name__ == "__main__":
    series, seat, path, *args = sys.argv[1:]
    rules = {"edit": play, "audit": audit}[series]
    play.play(seat, Path(path), args, rules.handle, rules.CELLS)
