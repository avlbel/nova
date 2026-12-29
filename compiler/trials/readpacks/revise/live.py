"""One private snapshot session per seat, reconstructed from its append-only log."""
import fcntl
import json
from pathlib import Path
from random import Random
import sys
import time

START = time.monotonic_ns()

from revision import BLOCKS, HERE, INTRO, PROMPT, TASK, patch, runpacks, versions
from task_cli import DENIED, DONE, read_log
from snapshot_cost import GUIDE, Client, Document, FULL, foreign, transform

COMMAND = "python3 -BS nova/compiler/trials/readpacks/revise/live.py work/r29061"
SEED = 29061
FORMS = ("full", "keep")


def schedule():
    seats = [(b, "RE" if b % 2 else "ER", f) for b in BLOCKS for f in FORMS]
    Random(SEED).shuffle(seats)
    return {f"s{i:02d}": role for i, role in enumerate(seats)}


def instruction(name):
    return PROMPT.format(cmd=COMMAND + " " + name)


class Session:
    def __init__(self, seat):
        self.seat = seat
        self.group, self.order, self.form = schedule()[seat]
        self.client = Client()
        self.index = 0
        self.phase = "card"
        self.first = None

    def send(self, args, check):
        if self.index >= 2 or not args:
            return DENIED
        task = self.order[self.index]
        key = self.seat, task
        a, b, c = (s.encode() for s in versions(self.group, task))
        if self.phase == "card":
            if args != ["card"]:
                return DENIED
            self.doc = Document(a)
            old = self.client.card(key, self.doc)
            self.doc.publish(b)
            self.phase = "update"
            return "\n".join((INTRO, GUIDE, "", old.decode()))
        if self.phase == "update":
            if args != ["update"]:
                return DENIED
            self.doc.publish(c)
            body = self.client.update(key, self.doc, delta=self.form == "keep")
            self.phase = "first"
            return TASK + "\n\n" + body.decode()
        if args == ["old"]:
            return a.decode()
        if args == ["new"]:
            body = self.client.update(key, self.doc, delta=False)
            assert body == FULL + c
            return c.decode()
        if len(args) != 2 or args[0] != self.phase:
            return DENIED
        expr = self.first if args == ["final", "same"] else args[1]
        try:
            expected = patch(self.group, task, expr).encode()
        except ValueError:
            return DENIED
        # Always stage against the editable snapshot, including after a reread.
        data = self.client.stage(key, self.doc, lambda raw: transform(raw, expr))
        assert data == expected
        if self.phase == "first":
            self.phase, self.first = "final", expr
            return check(data.decode())
        # No concurrent edits in the live tasks. Abort the run on protocol failure.
        if not self.client.commit(key, self.doc):
            raise RuntimeError("unexpected version conflict")
        assert self.doc.read().data == data
        self.index += 1
        self.phase, self.first = "card", None
        return DONE


def terminal(folder, seat, args):
    session = Session(seat)
    with (folder / (seat + ".jsonl")).open("a") as out:
        fcntl.flock(out, fcntl.LOCK_EX)
        history = read_log(folder, seat)
        for event in history:
            assert session.send(event["args"], lambda _: event["text"]) == event["text"]

        def check(text):
            return runpacks.kernels.bench.judge.single(folder / "kit", text)

        reply = session.send(args, check)
        event = dict(index=len(history), args=args, text=reply, start=START, end=time.monotonic_ns())
        print(json.dumps(event, ensure_ascii=False), file=out, flush=True)
    print(reply)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    terminal(Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3:])
