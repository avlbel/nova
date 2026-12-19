"""Freeze the participant-facing material, private grader digest and scoring settings."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.hints.case import (
    HERE,
    LAUNCH,
    SEATS,
    ARMS,
    DATA,
    CLIENTS,
    LIMIT,
    digest,
    module,
    lookup,
    old,
)
from trials.hints.play import card, hint, public, token_counter
from impact.why import explain


def seal(grader):
    tokens = token_counter()
    tasks = {}
    for m in DATA:
        reading = tokens(lookup(m, "read", list(CLIENTS[m])))
        assert reading < LIMIT
        wide = f"{DATA[m][2]} + " + old(m)
        message = hint(m, wide)
        assert public(m, wide) == "ok"
        assert "первая остановка" in message and "Вне неё" in message
        tasks[m] = dict(
            original=digest(module(m, old(m))),
            read_all=reading,
            why=digest(message),
            tokens=tokens(message),
            cards={arm: [digest(card(m, arm, b) + "\n") for b in (True, False)] for arm in ARMS},
        )
    return dict(
        tasks=tasks,
        seats={s: list(v) for s, v in SEATS.items()},
        launch={s: tokens(LAUNCH.format(tool="work/hint/" + s)) for s in SEATS},
        files={
            name: digest((HERE / name).read_text()) for name in ("case.py", "play.py", "measure.py")
        },
        explainer=digest(Path(explain.__file__).read_text()),
        oracle=digest(grader.read_text()),
    )


if __name__ == "__main__":
    path = HERE / "sealed.json"
    if len(sys.argv) > 1:
        data = seal(Path(sys.argv[1]))
        with path.open("x") as f:
            print(json.dumps(data, indent=2), file=f)
    else:
        data = json.loads(path.read_text())
        assert data == seal(HERE / "oracle.py")
    print("sealed", len(data["seats"]), data["oracle"])
