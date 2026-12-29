"""Private terminal for one participant. Sequential replay of an append-only transcript."""
import fcntl
import json
from pathlib import Path
import shlex
import sys
import time
from unittest.mock import patch as substitute

START = time.monotonic_ns()

from cards import (BUDGET, COMMAND, COMPILER, GUIDE, HERE, TASK, WINDOW, digest, edit,
                   excerpt, schedule, source)

sys.path[:0] = [str(COMPILER), str(HERE.parent/"readpacks"), str(HERE.parent/"readpacks/revise")]
from compiler01 import Compiler, Error
from retry_client import RetryClient
from retry import unified
from snapshot_client import Document, FULL, rcs

STALE = "STALE. Файл поменялся перед записью. Правка отклонена. Запроси update."
DENIED = "Неверная команда для этого шага."
DONE = "готово"


def check(raw):
    try:
        Compiler(raw.decode(), opt_ranges=True).build(library=True)
    except Error as exc:
        return f"{exc.code} {exc.pos} {exc.message}"
    return "ok"


def command(seat, args):
    if len(args) == 2 and args[0] == "edit":
        return f"{COMMAND} {seat} edit <<'PATCH'\n{args[1]}PATCH"
    return shlex.join([*COMMAND.split(), seat, *args])


class Session:
    def __init__(self, seat):
        self.seat = seat
        self.group, self.order, self.form = schedule()[seat]
        self.client = RetryClient()
        self.index = 0
        self.phase = "card"
        self.attempts = []
        self.commits = {}
        self.foreign = 0

    def begin(self, task):
        self.key = self.seat, task
        self.doc = Document(source(task, -1))
        self.base = self.doc.read().data
        self.phase, self.tries = "first", 0
        assert self.client.update(self.key, self.doc) == FULL + self.base
        intro = GUIDE + "\n\n" if not self.index else ""
        return intro + TASK[task] + "\n\n" + self.base.decode()

    def refresh(self, task):
        current = self.doc.read().data
        assert current == source(task, self.group)
        if self.form == "zero":
            with substitute("snapshot_client.render", side_effect=lambda a, b: unified(a, b, "-U0")) as fn:
                reply = self.client.update(self.key, self.doc)
                fn.assert_called_once_with(self.base, current)
        elif self.form == "rcs":
            reply = self.client.update(self.key, self.doc)
            if not reply.startswith(FULL):
                assert reply.startswith(rcs.NOTE)
                assert rcs._restore(self.base, reply[len(rcs.NOTE):], len(current)) == current
        else:
            reply = self.client.update(self.key, self.doc, delta=False)
            assert reply == FULL + current
            if self.form == "lines":
                lo, hi = WINDOW[task]
                reply = f"Строки {lo}–{hi} текущей версии\n".encode() + excerpt(current, lo, hi)
        if reply.startswith(FULL):
            assert reply == FULL + current
        self.phase, self.tries = "final", 0
        return reply.decode()

    def finish(self, status):
        self.client.evict()
        self.index += 1
        self.phase = "card"
        return status + (" NEXT" if self.index == 1 else " END")

    def send(self, args, judge=check):
        if self.index == 2:
            return DENIED
        task = self.order[self.index]
        if self.phase == "card":
            return self.begin(task) if args == ["card"] else DENIED
        if self.phase == "update":
            return self.refresh(task) if args == ["update"] else DENIED
        if args == ["again"]:
            full = self.client.update(self.key, self.doc, delta=False)
            assert full == FULL + self.doc.read().data
            return full.decode()
        if len(args) != 2 or args[0] != "edit":
            return DENIED

        self.tries += 1
        raw = self.doc.read().data
        before = self.phase == "first"
        assert raw == (self.base if before else source(task, self.group))
        try:
            changed = self.client.stage(self.key, self.doc, lambda data: edit(task, data, args[1]))
        except ValueError as exc:
            changed, result = None, "формат " + str(exc)
        else:
            result = judge(changed)
        self.attempts.append((task, self.phase, self.tries, changed, result))
        if result != "ok":
            if self.tries == BUDGET:
                return self.finish("Исчерпан лимит. " + result)
            return f"Ошибка {self.tries}/{BUDGET}. {result}"
        if before:
            target = source(task, self.group)
            self.doc.publish(target)
            assert not self.client.commit(self.key, self.doc, keep_on_conflict=True)
            assert not self.client.commit(self.key, self.doc)
            assert self.doc.read().data == target and self.client.retained() == len(raw)
            self.foreign += 1
            self.phase = "update"
            return STALE
        assert self.client.commit(self.key, self.doc)
        assert not self.client.commit(self.key, self.doc)
        assert self.doc.read().data == changed and not self.client.retained()
        self.commits[task] = changed
        return self.finish("Записано.")


def read_log(folder, seat):
    rows = (folder / (seat+".jsonl")).read_text().splitlines()
    events = []
    for index, row in enumerate(rows):
        e = json.loads(row)
        assert set(e) == {"index", "args", "text", "verdict", "start", "end"}
        assert e["index"] == index and isinstance(e["args"], list)
        assert all(isinstance(s, str) for s in e["args"])
        assert 0 < e["start"] <= e["end"] and (not events or events[-1]["end"] <= e["start"])
        events.append(e)
    return events


def replay(seat, events, *, cached=False):
    s = Session(seat)
    for e in events:
        judgments = []

        def judge(raw):
            answer = e["verdict"] if cached else check(raw)
            assert isinstance(answer, str) and answer
            judgments.append(answer)
            return answer

        assert s.send(e["args"], judge) == e["text"], (seat, e["index"])
        assert judgments == ([] if e["verdict"] is None else [e["verdict"]])
    return s


def terminal(folder, seat, args, start=None):
    if start is None:
        start = time.monotonic_ns()
    assert seat in schedule()
    if args == ["edit"]:
        args.append(sys.stdin.read())
    with (folder / (seat+".jsonl")).open("a") as out:
        fcntl.flock(out, fcntl.LOCK_EX)
        events = read_log(folder, seat)
        s = replay(seat, events, cached=True)
        judgments = []

        def judge(raw):
            judgments.append(check(raw))
            return judgments[0]

        reply = s.send(args, judge)
        event = dict(index=len(events), args=args, text=reply, verdict=judgments[0] if judgments else None,
                     start=start, end=time.monotonic_ns())
        print(json.dumps(event, ensure_ascii=False), file=out, flush=True)
    print(reply)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    terminal(Path(sys.argv[1]).resolve(), sys.argv[2], sys.argv[3:], START)
