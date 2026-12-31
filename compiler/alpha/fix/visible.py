"""A11.2. Preflight, preserve and replay independently of the A11 log."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from context import COMMAND, PROMPT, seats, visible
from prepare import ROOT, goal, source, stage
from task import COMMAND as OLD
from task import command, digest

BASE = ROOT / "visible"


def staging(root, cli, stream):
    stage(root, cli, stream)
    shutil.copyfile(ROOT / "context.py", root / "context.py")


def prepare(root):
    assert len(seats()) == 24
    for seat, (task, i, mode) in seats().items():
        src = source(task)
        assert src == (root / f"{task}.nova").read_bytes()
        src, start, done = visible(seat, [], src, "start", "", root)
        assert not done and start.count(COMMAND) == 2 and OLD not in start
        previous = [dict(op="start", done=False)]
        _, body, _ = visible(seat, previous, src, "body", "", root)
        assert start.count(body) == 1
        edit = '[", out)",", &mut out)"]\n'
        fixed, answer, done = visible(seat, previous, src, "put", edit, root)
        assert done and answer == "Принято. Заверши.\n" and fixed == goal(task)
        print(seat, task, i, mode, digest(start.encode()), digest(body.encode()))


def capture(root):
    assert set(p.stem for p in (root / "logs").glob("*.jsonl")) == set(seats())
    for name in ("context.py", "task.py"):
        assert (root / name).read_bytes() == (ROOT / name).read_bytes()
    lines = []
    for s in seats():
        log = (root / "logs" / (s + ".jsonl")).read_text().splitlines()
        assert 1 <= len(log) <= 7
        first = json.loads(log[0])["start"]
        for i, raw in enumerate(log):
            e = json.loads(raw)
            assert e["seat"] == s and e["index"] == i
            e["start"] -= first
            e["end"] -= first
            e["reply"] = digest(e.pop("answer").encode())
            e["module"] = digest(e.pop("text").encode())
            lines.append(json.dumps(e, sort_keys=True, ensure_ascii=False))
    with (BASE / "log.jsonl").open("x") as f:
        print("\n".join(lines), file=f)


def entries():
    results = {seat: [] for seat in seats()}
    for line in (BASE / "log.jsonl").read_text().splitlines():
        row = json.loads(line)
        results[row["seat"]].append(row)
    for s, group in results.items():
        assert group[0]["op"] == "start" and group[0]["start"] == 0
        end = 0
        for i, row in enumerate(group):
            assert row["index"] == i and end <= row["start"] <= row["end"]
            end = row["end"]
    return results


def replay(root):
    import tiktoken
    codec = tiktoken.get_encoding("o200k_base")
    tokens = lambda s: len(codec.encode(s))
    meta = (BASE / "preflight.txt").read_text().splitlines()
    for (s, rows), line in zip(entries().items(), meta, strict=True):
        task, i, mode = seats()[s]
        assert line.split()[:4] == [s, task, str(i), mode]
        src = source(task)
        a, b = tokens(PROMPT.replace("XX", s)), tokens("готово")
        calls, attempts = [], []
        for n, row in enumerate(rows):
            op, edit = row["op"], row["edit"]
            src, answer, done = visible(s, rows[:n], src, op, edit, root)
            assert digest(src) == row["module"] and done == row["done"]
            assert digest(answer.encode()) == row["reply"]
            if n == 0:
                assert row["reply"] == line.split()[4]
                body = visible(s, rows[:1], src, "body", "", root)[1]
                assert digest(body.encode()) == line.split()[5]
                visible_tokens = tokens(answer) - tokens(answer.replace(body, "", 1))
            if op == "put":
                assert edit.endswith("\n")
                attempts.append(dict(module=digest(src), accepted=answer.startswith("Принято.")))
            inc, out = tokens(answer), tokens(command(s, op, edit).replace(OLD, COMMAND, 1))
            calls.append([op, inc, out])
            a += inc
            b += out
        result = dict(seat=s, task=task, rep=i, mode=mode, incoming=a, outgoing=b,
                      initial=visible_tokens, ns=rows[-1]["end"], calls=calls, attempts=attempts)
        print(json.dumps(result, sort_keys=True))
    for name in ("context.py", "visible.py"):
        print(json.dumps(dict(tool=name, tokens=tokens((ROOT / name).read_text())), sort_keys=True))


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (3, 4, 5):
        raise SystemExit("python3 -B visible.py prepare|replay CLI_KIT STREAM_KIT [LIVE] | capture LIVE")
    if len(sys.argv) == 3:
        assert sys.argv[1] == "capture"
        capture(Path(sys.argv[2]))
    else:
        with TemporaryDirectory() as work:
            folder = Path(sys.argv[4]).absolute() if len(sys.argv) == 5 else Path(work) / "base"
            staging(folder, *(Path(v).absolute() for v in sys.argv[2:4]))
            assert sys.argv[1] in ("prepare", "replay")
            (prepare if sys.argv[1] == "prepare" else replay)(folder)
