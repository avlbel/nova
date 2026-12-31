"""Replay each seat from the initial module. Count only the visible technical protocol."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from prepare import ROOT, seats, stage, source
from task import PROMPT, command, digest, transition

LOG = ROOT / "log.jsonl"


def stopped():
    result = json.loads((ROOT / "stopped.json").read_text())
    assert set(result) <= set(seats()) and all(result.values())
    return result


def capture(work):
    assert not LOG.exists()
    assert (work / "task.py").read_bytes() == (ROOT / "task.py").read_bytes()
    exceptions = stopped()
    out = []
    for seat in seats():
        log = work / "logs" / (seat + ".jsonl")
        if not log.exists() and seat in exceptions:
            continue
        rows = [json.loads(row) for row in log.read_text().splitlines()]
        assert rows and (rows[-1]["done"] or seat in exceptions)
        origin = rows[0]["start"]
        for row in rows:
            row["start"] -= origin
            row["end"] -= origin
            row["module"] = digest(row.pop("text").encode())
            # Retain hashes of reads and diagnostics. Reconstruct them from the edits.
            row["reply"] = digest(row.pop("answer").encode())
            out.append(json.dumps(row, sort_keys=True, ensure_ascii=False))
    with LOG.open("x") as f:
        print("\n".join(out), file=f)


def entries():
    results = {seat: [] for seat in seats()}
    for line in LOG.read_text().splitlines():
        row = json.loads(line)
        results[row["seat"]].append(row)
    for seat, group in results.items():
        assert group or seat in stopped()
        if group:
            assert group[0]["start"] == 0 and group[0]["op"] == "start"
            assert group[-1]["done"] or seat in stopped()
            end = 0
            for index, row in enumerate(group):
                assert row["index"] == index and end <= row["start"] <= row["end"]
                end = row["end"]
    return results


def replay(work):
    import tiktoken
    codec = tiktoken.get_encoding("o200k_base")
    tokens = lambda s: len(codec.encode(s))
    for seat, group in entries().items():
        task, i, mode = seats()[seat]
        raw = source(task)
        prompt = tokens(PROMPT.replace("XX", seat))
        incoming, outgoing = prompt, tokens("готово") if seat not in stopped() else 0
        attempts = []
        calls = []
        for n, row in enumerate(group):
            edit = row["edit"]
            op = row["op"]
            raw, response, done = transition(seat, group[:n], raw, op, edit, work)
            assert digest(raw) == row["module"] and done == row["done"]
            assert digest(response.encode()) == row["reply"]
            assert op != "put" or edit.endswith("\n")
            if op == "put":
                attempts.append(dict(module=digest(raw), accepted=response.startswith("Принято.")))
            a, b = tokens(response), tokens(command(seat, op, edit))
            incoming += a
            outgoing += b
            calls.append([op, a, b])
        elapsed = group[-1]["end"] if group else None
        result = dict(seat=seat, task=task, rep=i, mode=mode, calls=calls, attempts=attempts,
                      prompt=prompt, incoming=incoming, outgoing=outgoing, ns=elapsed)
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if len(sys.argv) == 3 and sys.argv[1] == "capture":
        capture(Path(sys.argv[2]).absolute())
    elif len(sys.argv) == 3:
        with TemporaryDirectory() as tmp:
            work = Path(tmp) / "replay"
            stage(work, *(Path(x).absolute() for x in sys.argv[1:]))
            replay(work)
    else:
        raise SystemExit("python3 -B records.py CLI_KIT STREAM_KIT | capture LIVE_DIRECTORY")
