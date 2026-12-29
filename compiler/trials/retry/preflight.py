"""A complete dry run without a participant or an implementation of either task."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO

from cards import FORMS, GUIDE, TASK, WINDOW, config, digest, edit, excerpt, instruction, schedule, source
from desk import DENIED, FULL, STALE, Session, check, read_log, replay, terminal


def harmless(task, block):
    old = ("    s.remaining = " + str(config(task, block)[0]) if task == "W"
           else source(task, block).decode().splitlines()[66])
    left, right = old.split(" = ")
    return ["edit", f"<<<\n{old}\n===\n{left} = ({right})\n>>>\n"]


def control(seat):
    s = Session(seat)
    data = {"assignment": list(schedule()[seat]), "prompt": digest(instruction(seat).encode())}
    for i, t in enumerate(s.order):
        raw, updated = source(t, -1), source(t, s.group)
        card = s.send(["card"])
        assert card == ("" if i else GUIDE+"\n\n") + TASK[t]+"\n\n"+raw.decode()
        assert s.send(["update"]) == DENIED
        assert s.send(["again"]).encode() == FULL+raw
        assert s.send(harmless(t, -1)) == STALE
        assert s.send(harmless(t, -1)) == DENIED
        assert s.send(["again"]) == DENIED
        change = s.send(["update"]).encode()
        assert raw != updated
        if s.form == "lines":
            assert change.endswith(excerpt(updated, *WINDOW[t]))
        if s.form == "full":
            assert change == FULL+updated
        assert s.send(["again"]).encode() == FULL+updated
        assert "формат" in s.send(harmless(t, -1))
        assert s.send(harmless(t, s.group)) == "Записано. " + ("END" if i else "NEXT")
        assert s.commits[t] == edit(t, updated, harmless(t, s.group)[1])
        data[t] = list(map(digest, (raw, updated, card.encode(), change)))
    assert s.foreign == 2 and s.send(["card"]) == DENIED and not s.client.retained()
    return data


def errors():
    for t in TASK:
        raw = source(t, -1)
        _, valid = harmless(t, -1)
        for bad in ("", "<<<\n===\n>>>", valid+valid, valid+"\n",
                    "<<<\n"+raw.decode().splitlines()[0]+"\n===\nX\n>>>\n"):
            try:
                edit(t, raw, bad)
            except ValueError:
                pass
            else:
                raise AssertionError((t, bad))
    with TemporaryDirectory() as root:
        folder = Path(root)
        seat = "p00"
        task = schedule()[seat][1][0]
        bad = harmless(task, -1)[1].replace("= (", "= unknown + (")
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            for args in [["card"], ["edit", bad], ["edit", ""], ["edit", "@"],
                         ["card"], ["edit", "X"], ["edit", "Y"], ["edit", "Z"]]:
                terminal(folder, seat, args)
        log = read_log(folder, seat)
        assert "E_TYPE" in log[1]["text"] and log[3]["text"].endswith("NEXT")
        assert log[-1]["text"].endswith("END") and not replay(seat, log).commits
        for key in ("text", "verdict"):
            try:
                replay(seat, [log[0], dict(log[1], **{key: "x"})])
            except AssertionError:
                pass
            else:
                raise AssertionError(key)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    errors()
    print(json.dumps({seat: control(seat) for seat in schedule()}, indent=1, sort_keys=True))
