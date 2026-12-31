"""Stage the identical files and reuse the exact A11 editor and accounting."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from oracle import EDIT, LAB, ROOT, apply, digest, goal, move, seats, source
from order import command, PROMPT, card
import records as ledger

# Use A11's anonymizer and replay loop with this lab's editor and seats.
ledger.LOG = ROOT / "log.jsonl"


def stopped():
    exceptions = json.loads((ROOT / "stopped.json").read_text())
    assert set(exceptions) <= set(seats()) and all(exceptions.values())
    return exceptions


ledger.stopped = stopped
ledger.seats, ledger.command, ledger.PROMPT = seats, command, PROMPT
ledger.source, ledger.transition = lambda task: source(), move


def prepare(root, stream):
    root.mkdir()
    (root / "logs").mkdir()
    shutil.copytree(stream, root/"stream")
    shutil.copyfile(LAB/"fix/task.py", root/"task.py")
    shutil.copyfile(ROOT/"order.py", root/"order.py")
    for t in ("D", "T"):
        (root/(t+".nova")).write_bytes(source())


def preflight(root):
    assert len(seats()) == 24
    for s, (task, i, mode) in seats().items():
        raw = source()
        src, start, done = move(s, [], raw, "start", "", root)
        assert not done and src == raw and start.startswith(card(s)+raw.decode())
        err = json.loads(start[len(card(s)+raw.decode()):])
        hint = err.pop("suggest", None)
        assert err["code"] == "B4_PROFILE" and err["reason"] == "body"
        assert (hint is not None) == (mode == "hint")
        if hint:
            assert hint["checked"] and apply(raw, json.dumps([hint["at"], hint["insert"]])) == goal("D")
        previous = [dict(op="start", done=False)]
        for t, edit in EDIT.items():
            src, response, done = move(s, previous, raw, "put", edit, root)
            assert src == goal(t) and done and response == "Принято. Заверши.\n"
        for edit in ("!\n", "[]\n", '["dst)", "unknown)"]\n'):
            src, response, done = move(s, previous, raw, "put", edit, root)
            assert not done and response.endswith("Исправь и повтори.\n")
        print(s, task, i, mode, digest(start.encode()), digest(goal(task)))


def capture(root):
    assert (root/"order.py").read_bytes() == (ROOT/"order.py").read_bytes()
    assert {p.stem for p in (root/"logs").glob("*.jsonl")} | set(ledger.stopped()) == set(seats())
    ledger.capture(root)


def replay(root):
    import tiktoken
    ledger.replay(root)
    codec = tiktoken.get_encoding("o200k_base")
    tokens = lambda s: len(codec.encode(s))
    for file in ("route.nova", "../fix/task.py", "order.py", "protocol.py", "oracle.py"):
        print(json.dumps(dict(tool=file, tokens=tokens((ROOT/file).read_text())), sort_keys=True))
    for t in ("D", "T"):
        assert len({tokens(card(s)) for s, (name, _, _) in seats().items() if name == t}) == 1
        s = next(s for s, (name, _, _) in seats().items() if name == t)
        print(json.dumps(dict(task=t, card=tokens(card(s))), sort_keys=True))


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (3, 4):
        raise SystemExit("python3 -B protocol.py prepare|replay STREAM [LIVE] | capture LIVE")
    if sys.argv[1] == "capture":
        capture(Path(sys.argv[2]))
    else:
        with TemporaryDirectory() as work:
            folder = Path(sys.argv[3]).absolute() if len(sys.argv) == 4 else Path(work)/"prep"
            prepare(folder, Path(sys.argv[2]).absolute())
            {"prepare": preflight, "replay": replay}[sys.argv[1]](folder)
