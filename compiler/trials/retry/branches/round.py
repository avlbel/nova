"""One private Queue task per participant, using the existing retry protocol."""
from contextlib import contextmanager
import os
from pathlib import Path
from random import Random
import sys
import time
from unittest.mock import patch

START = time.monotonic_ns()
HERE = Path(__file__).resolve().parent
RETRY = Path(os.environ.get("NOVA_RETRY_ROOT", HERE.parent)).resolve(strict=True)
sys.path.insert(0, str(RETRY))

from cards import GUIDE
import desk
from variant import build

COMMAND = "python3 -BS work/qbench/compiler/trials/retry/branches/round.py work/q2912"
PROMPT = """Участвуешь в запрошенном владельцем Nova эксперименте с независимыми программирующими агентами. Твоя задача — одна правка Queue через подготовленный терминал. Из /workspace через functions.exec и tools.exec_command запускай только
{cmd} card
по одному вызову, печатай весь stdout (max_output_tokens:6000). Команда card выдаст задание и исходник. Меняй только card по инструкции. Никаких иных команд, файлов, поиска, подсказок или делегирования. В конце ответь только «готово»."""
NOTE = GUIDE.split(" После NEXT")[0] + " После END ответь только «готово»."
MODES = ("base", "elseif")


def seats():
    rng = Random(29121)
    pairs = [(b, i) for b in range(6) for i in range(3)]
    rng.shuffle(pairs)
    assignments = {}
    for pair in pairs:
        order = list(MODES)
        rng.shuffle(order)
        for mode in order:
            assignments[f"q{len(assignments):02d}"] = (*pair, mode)
    return assignments


def schedule():
    return {key: (b, "Q", "zero") for key, (b, _, _) in seats().items()}


def invitation(key):
    assert key in seats()
    return PROMPT.format(cmd=COMMAND+" "+key)


class Session(desk.Session):
    def finish(self, status):
        self.client.evict()
        self.index = 2  # The original terminal uses 2 for a closed session.
        self.phase = "card"
        return status + " END"


def judge(raw, mode):
    try:
        build(raw.decode(), mode)
    except desk.Error as exc:
        return f"{exc.code} {exc.pos} {exc.message}"
    return "ok"


@contextmanager
def assigned(key):
    """One participant per process. Replay checks all prior replies in the same arm."""
    mode = seats()[key][2]
    with patch.multiple(desk, schedule=schedule, Session=Session, COMMAND=COMMAND, GUIDE=NOTE,
                        check=lambda raw: judge(raw, mode)):
        yield


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    key = sys.argv[2]
    with assigned(key):
        desk.terminal(Path(sys.argv[1]).resolve(), key, sys.argv[3:], START)
