"""Preserve local wire replies, submitted programs and relative command intervals."""
from hashlib import sha256
import json
from pathlib import Path
import sys

from send import seats, command, PROMPT, reply, card
from judge import ROOT


def store(live):
    archive = ROOT / "submissions"
    archive.mkdir()
    with (ROOT / "log.jsonl").open("x", encoding="utf-8") as log:
        for seat in seats():
            wire = live / "logs" / (seat + ".jsonl")
            rows = [json.loads(line) for line in wire.read_text().splitlines()]
            assert 2 <= len(rows) <= 4
            origin = rows[0]["start"]
            for i, row in enumerate(rows):
                assert row["seat"] == seat and row["index"] == i
                s = row.pop("source")
                if i == 0:
                    assert s is None and row["answer"] == card(seat, live)
                    row["card"] = sha256(row.pop("answer").encode()).hexdigest()
                else:
                    file = f"{seat}-{i}.nova"
                    (archive / file).write_bytes(s.encode())
                    row.update(file=file, digest=sha256(s.encode()).hexdigest())
                for key in ("start", "end"):
                    row[key] -= origin
                print(json.dumps(row, ensure_ascii=False, sort_keys=True), file=log)


def records():
    rows = {s: [] for s in seats()}
    for line in (ROOT / "log.jsonl").read_text().splitlines():
        obj = json.loads(line)
        rows[obj["seat"]].append(obj)
    return rows


def replay(live):
    import tiktoken
    encoder = tiktoken.get_encoding("o200k_base")
    tokens = lambda s: len(encoder.encode(s))
    for seat, rows in records().items():
        name, rep, mode = seats()[seat]
        intro = card(seat, live)
        digest = sha256(intro.encode()).hexdigest()
        assert rows[0]["card"] == digest
        assert f"{seat} {name} {rep} {mode} {digest}" in (ROOT / "preflight.txt").read_text().splitlines()
        incoming = tokens(PROMPT.replace("XX", seat))
        outgoing = tokens("готово")
        # A local data handling clarification before read. No task information.
        plus_in, plus_out = (77, 40) if seat == "09" else (0, 0)
        elapsed = last = 0
        for i, row in enumerate(rows):
            assert row["index"] == i and last <= row["start"] <= row["end"]
            elapsed += row["end"] - row["start"]
            last = row["end"]
            src, response = None, intro
            if i:
                src = (ROOT / "submissions" / row["file"]).read_text()
                assert sha256(src.encode()).hexdigest() == row["digest"]
                response = reply(seat, src, i, live)
                assert response == row["answer"]
                assert response.endswith("Заверши.\n") == (i == len(rows) - 1)
            incoming += tokens(response)
            outgoing += tokens(command(seat, src))
        assert rows[-1]["answer"].startswith("Принято.")
        yield dict(seat=seat, task=name, rep=rep, mode=mode, commands=len(rows),
                   errors=len(rows) - 2, card=tokens(intro), input=incoming+plus_in,
                   output=outgoing+plus_out, extra_in=plus_in, extra_out=plus_out,
                   command_ns=elapsed, interval_ns=last, final=rows[-1]["digest"])


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3):
        raise SystemExit("python3 -B records.py TERMINAL [--capture]")
    folder = Path(sys.argv[1])
    if len(sys.argv) == 3:
        assert sys.argv[2] == "--capture"
        store(folder)
    for result in replay(folder):
        print(json.dumps(result, sort_keys=True))
