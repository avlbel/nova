"""One separate pilot seat. Test the transport without showing the target task."""
from pathlib import Path
import sys
from time import monotonic_ns
from unittest.mock import patch

t = monotonic_ns()
base = Path(__file__).resolve().parent
sys.path.insert(0, str(base.parents[1] / "nova/compiler/trials/retry/branches/flights"))
from experiment import NOTE, Session, cards, desk

COMMAND = "python3 -BS work/p2917/pilot.py"
TASK = "Prices. В функции charge верни удвоенное значение price(x), сохранив вызов price и интерфейс charge. Гарантировано x < 100."
TEXT = b"""fn price(x: usize) -> usize {
    return x + 1
}

fn charge(x: usize) -> usize {
    return price(x)
}
"""


def source(task, revision):
    assert task == "P" and revision in (-1, 0)
    return TEXT if revision < 0 else TEXT.replace(b"x + 1", b"x + 2")


def pilot():
    return patch.multiple(desk, schedule=lambda:{"p00":(0, "P", "zero")}, Session=Session,
                          COMMAND=COMMAND, GUIDE=NOTE, TASK={"P":TASK}, source=source)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    with pilot(), patch.object(cards, "ZONES", {"P":[(5,7)]}):
        desk.terminal(base, sys.argv[1], sys.argv[2:], t)
