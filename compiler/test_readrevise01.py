"""Exercise the revision terminal and its records without live agents or compilers."""
from pathlib import Path
import shutil
import subprocess as sp
import sys
import unittest


HERE = Path(__file__).resolve().parent/"trials/readpacks/revise"


@unittest.skipUnless(shutil.which("diff"), "requires GNU diff")
class RevisionTerminal(unittest.TestCase):
    def invoke(self, script):
        p = sp.run([sys.executable, "-BS", "-c", script], cwd=HERE, text=True,
                   capture_output=True, timeout=45)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_two_tasks_and_rereads(self):
        self.invoke(r"""
from hashlib import sha256
from revision import schedule, versions
from task_cli import DENIED, DONE, position, response
from rcs_packet import NOTE, _diff

forms = set()
for seat, (block, order, form) in schedule().items():
    forms.add(form)
    history, checked = [], []
    def check(text):
        checked.append(text)
        return "0"
    def send(*args):
        reply = response(seat, history, list(args), check)
        history.append(dict(args=list(args), text=reply))
        return reply
    for i, task in enumerate(order):
        a, b, c = versions(block, task)
        token = sha256(a.encode()).hexdigest()
        assert position(history) == ("card", i, None)
        assert send("old") == send("new") == send("update") == DENIED
        card = send("card")
        assert a in card and c not in card
        assert send("old") == send("new") == send("card") == DENIED
        assert send("first", "u%m") == send("final", "same") == DENIED
        assert position(history) == ("update", i, None)
        if form == "seen":
            assert token in card
            assert send("update") == DENIED
            update = send("update", token)
            if a == b:
                assert "RCS " in update and (NOTE + _diff(b.encode(), c.encode())).decode() in update
            else:
                assert "STALE " in update and c in update
        else:
            assert send("update", token) == DENIED
            update = send("update")
            if form == "full":
                assert c in update
            else:
                assert form == "diff"
                assert (NOTE + _diff(b.encode(), c.encode())).decode() in update
        assert position(history) == ("first", i, None)
        assert send("update") == send("final", "same") == DENIED
        assert send("old") == a and send("new") == c
        expr = "(u+v*3)%m"
        assert send("first", expr) == "0"
        assert send("old") == a and send("new") == c
        assert send("first", "u%m") == DENIED
        assert position(history) == ("final", i, expr)
        assert send("final", "same" if i == 0 else "v%m") == DONE
        assert len(checked) == i+1
        changed = [(x,y) for x,y in zip(c.splitlines(), checked[-1].splitlines(), strict=True)
                   if x != y]
        assert len(changed) == 1 and changed[0][1].strip() == "return "+expr
    assert position(history) == ("card", 2, None)
    assert send("card") == send("new") == send("final", "same") == DENIED
assert forms == {"full", "diff", "seen"}
""")

    def test_bad_digest_then_foreign_digest(self):
        self.invoke(r"""
from hashlib import sha256
from revision import schedule, versions
from task_cli import DENIED, position, response

states = set()
for seat, (block, order, form) in schedule().items():
    if form != "seen":
        continue
    a, b, c = versions(block, order[0])
    states.add(a == b)
    history = []
    def send(*args):
        reply = response(seat, history, list(args), None)
        history.append(dict(args=list(args), text=reply))
        return reply
    assert send("card") != DENIED
    for bad in ("", "0"*63, "0"*65, "A"*64, "z"*64, "0"*64+"\n"):
        assert send("update", bad) == DENIED
        assert position(history) == ("update", 0, None)
    foreign = sha256(b"unrelated snapshot").hexdigest()
    checksum = sha256(c.encode()).hexdigest()
    assert foreign not in (sha256(a.encode()).hexdigest(), sha256(b.encode()).hexdigest(), checksum)
    result = send("update", foreign)
    assert f"STALE {len(c.encode())} {checksum}\n{c}" in result
    assert position(history) == ("first", 0, None)
    assert send("new") == c
assert states == {False, True}
""")

    def test_invalid_edits_and_rejected_first(self):
        self.invoke(r"""
from revision import schedule
from task_cli import DENIED, DONE, position, response

seat = next(s for s, (_, _, form) in schedule().items() if form == "full")
history, checked = [], []
def reject(text):
    checked.append(text)
    return "1"
def send(*args):
    reply = response(seat, history, list(args), reject)
    history.append(dict(args=list(args), text=reply))
    return reply
assert send("card") != DENIED and send("update") != DENIED
for phase, previous in (("first", None), ("final", "v%m")):
    for bad in ("x%m", "u(v)%m", "u+v%m", "u**3%m", "u*12%m", "u;v%m",
                "u\x00%m", "("*31+"u"+")"*31+"%m"):
        assert send(phase, bad) == DENIED
        assert position(history) == (phase, 0, previous)
    if phase == "first":
        assert not checked
        assert send("first", "v%m") == "1"
assert send("final", "(u+w)%m") == DONE
assert position(history) == ("card", 1, None)
assert len(checked) == 1
""")

    def test_records_and_corruption(self):
        self.invoke(r"""
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import json
import shutil
import replay
from revision import HERE

saved = replay.replay()
assert len(saved) == 48
with TemporaryDirectory() as work, patch.object(replay, "verify"):
    logs = Path(work)/"logs"
    shutil.copytree(HERE/"logs",logs)
    original = (logs/"s00.jsonl").read_text().splitlines()
    def refuse(lines):
        (logs/"s00.jsonl").write_text("\n".join(lines)+"\n")
        try:
            replay.extract(logs,saved=saved)
        except AssertionError:
            return
        raise AssertionError("altered log accepted")
    refuse(original[:-1])
    for key in ("card","first"):
        rows = [json.loads(line) for line in original]
        event = next(r for r in rows if r["args"][0] == key)
        event["text"] += "!"
        refuse([json.dumps(r) for r in rows])
""")
