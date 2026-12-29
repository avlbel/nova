"""Freeze assignment and exercise the real terminal without solving a task."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from round import HERE, RETRY, MODES, assigned, desk, invitation, seats
from cards import digest, source, edit
from preflight import harmless
from wq_seal import verify


def exercise(key):
    b, repeat, mode = seats()[key]
    with TemporaryDirectory() as work, assigned(key):
        folder = Path(work)

        def ask(args):
            output = StringIO()
            with redirect_stdout(output):
                desk.terminal(folder, key, args)
            return output.getvalue()

        initial = source("Q", -1)
        card = ask(["card"])
        assert card.endswith(initial.decode()+"\n") and "NEXT" not in card
        assert ask(["update"]) == desk.DENIED+"\n"
        assert ask(harmless("Q", -1)) == desk.STALE+"\n"
        update = ask(["update"])
        assert update.startswith("---") or "@@ " in update
        assert "формат" in ask(harmless("Q", -1))
        assert ask(harmless("Q", b)) == "Записано. END\n"
        assert ask(["card"]) == desk.DENIED+"\n"
        session = desk.replay(key, desk.read_log(folder, key))
        assert session.foreign == 1 and not session.client.retained()
        assert session.commits == {"Q": edit("Q",source("Q",b),harmless("Q",b)[1])}
        assert "else if" not in card + invitation(key)
        return dict(block=b, repeat=repeat, mode=mode, invite=digest(invitation(key).encode()),
                    card=digest(card.encode()), update=digest(update.encode()),
                    source=digest(initial), changed=digest(source("Q", b)))


def freeze():
    verify()
    data = {key: exercise(key) for key in seats()}
    assert len({r["card"] for r in data.values()}) == 1
    assert len({r["update"] for r in data.values()}) == 6
    assert sorted(seats().values()) == [(b,i,m) for b in range(6) for i in range(3) for m in MODES]
    targets = [HERE/name for name in ("PLAN.md","variant.py","round.py","lock.py","issue.py","emit.py","collect.py","native.py")]
    targets.extend(RETRY/name for name in ("locked.json","scoring.py","wq_measure.py","zed/series.py","zed/queue/queue.zed","zed/queue/queue_adapter.c"))
    return dict(seats=data, files={path.name:digest(path.read_bytes()) for path in targets})


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    result = json.dumps(freeze(), sort_keys=True, indent=1)+"\n"
    if sys.argv[1:] == ["--print"]:
        print(result, end="")
    else:
        assert sys.argv[1:] == [] and result == (HERE/"locked.json").read_text()
        print("36 seats and all terminal checks match")
