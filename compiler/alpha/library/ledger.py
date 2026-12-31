"""Preserve collected clients and relative durations. Recount all visible messages."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from play import PROMPT, ROOT, card, command, digest, reply, seats, unit

SOURCES = ROOT / "submissions"
LOG = ROOT / "log.jsonl"


def stopped():
    reasons = json.loads((ROOT / "stopped.json").read_text())
    assert set(reasons) <= set(seats()) and all(isinstance(s, str) and s for s in reasons.values())
    return reasons


def capture(folder):
    assert not LOG.exists() and not SOURCES.exists()
    # Do not publish a partial set when the last transcript is inconsistent.
    interrupted = stopped()
    with TemporaryDirectory(dir=ROOT) as temp:
        path = Path(temp)
        archive = path / "submissions"
        archive.mkdir()
        lines = []
        for seat in seats():
            wire = folder / "logs" / (seat + ".jsonl")
            if seat in interrupted and not wire.exists():
                continue
            group = [json.loads(s) for s in wire.read_text().splitlines()]
            assert 0 < len(group) <= 4
            if seat not in interrupted:
                assert len(group) >= 2 and group[-1]["answer"].endswith("Заверши.\\n")
            origin = group[0]["start"]
            for i, row in enumerate(group):
                assert row["seat"] == seat and row["index"] == i
                src = row.pop("source")
                if i == 0:
                    assert src is None and row["answer"] == card(seat)
                    row["card"] = digest(row.pop("answer").encode())
                else:
                    file = f"{seat}-{i}.nova"
                    raw = src.encode()
                    (archive / file).write_bytes(raw)
                    row.update(file=file, source=digest(raw), module=digest(unit(raw, row["use"])))
                for name in ("start", "end"):
                    row[name] -= origin
                lines.append(json.dumps(row, ensure_ascii=False, sort_keys=True))
        (path / "log.jsonl").write_text("".join(s + "\\n" for s in lines), encoding="utf-8")
        archive.rename(SOURCES)
        (path / "log.jsonl").rename(LOG)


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
    interrupted = stopped()
    assert {r["seat"] for r in logs} | set(interrupted) == set(seats())
    assert {r["file"] for r in logs if r["index"]} == {p.name for p in SOURCES.iterdir()}
    frozen = (ROOT / "preflight.txt").read_text().splitlines()
    for seat, (task, rep, mode) in seats().items():
        group = [r for r in logs if r["seat"] == seat]
        assert (0 if seat in interrupted else 2) <= len(group) <= 4
        if not group:
            yield seat, group
            continue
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
            assert answer.endswith("Заверши.\n") == (i == len(group)-1 and seat not in interrupted)
            if not answer.startswith("Принято."):
                assert json.loads(answer.splitlines()[0])["code"]
                assert (i == 3) == (i == len(group)-1 and seat not in interrupted)
        yield seat, group


def observe(kit, extras):
    import tiktoken
    encoder = tiktoken.get_encoding("o200k_base")
    tokens = lambda s: len(encoder.encode(s))
    assert set(extras) <= set(seats())
    interrupted = stopped()
    for seat, group in verified():
        task, rep, mode = seats()[seat]
        intro = card(seat) if group else ""
        incoming = tokens(PROMPT.replace("XX", seat)) + tokens(intro)
        outgoing = (tokens(command(seat)) if group else 0) + (0 if seat in interrupted else tokens("готово"))
        errors = 0
        for row in group[1:]:
            raw = read(row)
            response = reply(kit, raw, row["use"], row["index"])
            assert response == row["answer"]
            incoming += tokens(response)
            outgoing += tokens(command(seat, raw.decode(), row["use"]))
            errors += not response.startswith("Принято.")
        plus_in, plus_out = extras.get(seat, [0, 0])
        last = group[-1] if group else {"end": 0}
        yield dict(seat=seat, task=task, rep=rep, mode=mode, commands=len(group),
                   errors=errors, use=last.get("use", False), card=tokens(intro), input=incoming+plus_in,
                   output=outgoing+plus_out, extra_in=plus_in, extra_out=plus_out,
                   command_ns=sum(r["end"]-r["start"] for r in group),
                   interval_ns=last["end"], first=group[1]["module"] if len(group) > 1 else None,
                   final=last.get("module"), stopped=seat in interrupted)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 4):
        raise SystemExit("python3 -B ledger.py STREAM_KIT [--capture TERMINAL]")
    if len(sys.argv) == 4:
        assert sys.argv[2] == "--capture"
        capture(Path(sys.argv[3]))
    extras = json.loads((ROOT / "extra.json").read_text())
    for row in observe(Path(sys.argv[1]), extras):
        print(json.dumps(row, sort_keys=True))
