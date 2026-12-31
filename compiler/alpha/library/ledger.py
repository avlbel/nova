"""Preserve collected clients and relative durations. Recount all visible messages."""
import json
from pathlib import Path
import sys

from play import PROMPT, ROOT, card, command, digest, reply, seats, unit

SOURCES = ROOT / "submissions"
LOG = ROOT / "log.jsonl"


def capture(folder):
    SOURCES.mkdir()
    with LOG.open("x", encoding="utf-8") as out:
        for seat in seats():
            wire = folder / "logs" / (seat + ".jsonl")
            rows = [json.loads(s) for s in wire.read_text().splitlines()]
            assert 2 <= len(rows) <= 4
            origin = rows[0]["start"]
            for i, row in enumerate(rows):
                assert row["seat"] == seat and row["index"] == i
                src = row.pop("source")
                if i == 0:
                    assert src is None and row["answer"] == card(seat)
                    row["card"] = digest(row.pop("answer").encode())
                else:
                    file = f"{seat}-{i}.nova"
                    raw = src.encode()
                    (SOURCES / file).write_bytes(raw)
                    row.update(file=file, source=digest(raw), module=digest(unit(raw, row["use"])))
                for name in ("start", "end"):
                    row[name] -= origin
                print(json.dumps(row, ensure_ascii=False, sort_keys=True), file=out)


def rows():
    return [json.loads(s) for s in LOG.read_text().splitlines()]


def read(row):
    assert row["file"] == f'{row["seat"]}-{row["index"]}.nova'
    raw = (SOURCES / row["file"]).read_bytes()
    assert digest(raw) == row["source"]
    assert digest(unit(raw, row["use"])) == row["module"]
    return raw


def verified():
    logs = rows()
    assert {r["seat"] for r in logs} == set(seats())
    assert {r["file"] for r in logs if r["index"]} == {p.name for p in SOURCES.iterdir()}
    frozen = (ROOT / "preflight.txt").read_text().splitlines()
    for seat, (task, rep, mode) in seats().items():
        group = [r for r in logs if r["seat"] == seat]
        assert 2 <= len(group) <= 4
        prompt = PROMPT.replace("XX", seat)
        intro = card(seat)
        assert not group[0]["use"] and group[0]["start"] == 0
        assert group[0]["card"] == digest(intro.encode())
        assert (f'{seat} {task} {rep} {mode} {digest(prompt.encode())} {group[0]["card"]}'
                in frozen)
        last = 0
        for i, row in enumerate(group):
            assert row["index"] == i and last <= row["start"] <= row["end"]
            last = row["end"]
            if not i:
                continue
            assert not row["use"] or mode == "library"
            read(row)
            answer = row["answer"]
            assert answer.endswith("Заверши.\n") == (i == len(group)-1)
            if not answer.startswith("Принято."):
                assert json.loads(answer.splitlines()[0])["code"]
                assert (i == 3) == (i == len(group)-1)
        yield seat, group


def observe(kit, extras):
    import tiktoken
    encoder = tiktoken.get_encoding("o200k_base")
    tokens = lambda s: len(encoder.encode(s))
    assert set(extras) <= set(seats())
    for seat, group in verified():
        task, rep, mode = seats()[seat]
        intro = card(seat)
        incoming = tokens(PROMPT.replace("XX", seat)) + tokens(intro)
        outgoing = tokens(command(seat)) + tokens("готово")
        errors = 0
        for row in group[1:]:
            raw = read(row)
            response = reply(kit, raw, row["use"], row["index"])
            assert response == row["answer"]
            incoming += tokens(response)
            outgoing += tokens(command(seat, raw.decode(), row["use"]))
            errors += not response.startswith("Принято.")
        plus_in, plus_out = extras.get(seat, [0, 0])
        last = group[-1]
        yield dict(seat=seat, task=task, rep=rep, mode=mode, commands=len(group),
                   errors=errors, use=last["use"], card=tokens(intro), input=incoming+plus_in,
                   output=outgoing+plus_out, extra_in=plus_in, extra_out=plus_out,
                   command_ns=sum(r["end"]-r["start"] for r in group),
                   interval_ns=last["end"], first=group[1]["module"], final=last["module"])


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 4):
        raise SystemExit("python3 -B ledger.py STREAM_KIT [--capture TERMINAL]")
    if len(sys.argv) == 4:
        assert sys.argv[2] == "--capture"
        capture(Path(sys.argv[3]))
    extras = json.loads((ROOT / "extra.json").read_text())
    for row in observe(Path(sys.argv[1]), extras):
        print(json.dumps(row, sort_keys=True))
