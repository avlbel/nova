"""Reconstruct the exact compilable submissions and account for every recorded action."""
from collections import Counter
import csv
import json
from pathlib import Path

from cards import digest, HERE, instruction, schedule
from desk import DONE, DENIED, STALE, command, read_log, replay

LIVE = HERE / "live"


def save_csv(file, rows):
    with file.open("x", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def table(file):
    with file.open(newline="") as f:
        return list(csv.DictReader(f))


def capture(folder=LIVE):
    """Key the corpus by the actual bytes, including whitespace, within a version."""
    sources, attempts, sessions = {}, [], {}
    for seat in schedule():
        events = read_log(folder, seat)
        s = sessions[seat] = replay(seat, events)
        for t, phase, index, changed, verdict in s.attempts:
            block = s.group if phase == "final" else -1
            if verdict == "ok":
                key = (t, block, digest(changed))
                assert sources.setdefault(key, changed) == changed
            attempts.append(dict(seat=seat, task=t, block=block, phase=phase, attempt=index,
                                 verdict=verdict, sha=digest(changed) if changed else ""))
    return sources, attempts, sessions


def count(folder=LIVE):
    from reader import tokens
    replies = json.loads((folder / "responses.json").read_text())
    assert set(replies) == set(schedule())
    for seat, (group, order, mode) in schedule().items():
        events = read_log(folder, seat)
        # Shared invitation and final. Store counts doubled to keep exact half tokens.
        final, asked, answered = replies[seat]
        intro = tokens(instruction(seat))
        end = tokens(final)
        for index, t in enumerate(order):
            section = []
            while events:
                e = events.pop(0)
                section.append(e)
                if e["text"].endswith((" NEXT", " END")):
                    break
            actions = Counter(e["args"][0] for e in section)
            messages = sum(tokens(e["text"]+"\n") for e in section)
            writes = sum(tokens(command(seat, e["args"])) for e in section)
            retries = sum(e["text"].startswith(("Ошибка", "Исчерпан")) for e in section)
            stale = sum(e["text"] == STALE for e in section)
            denied = sum(e["text"] == DENIED for e in section)
            update = sum(tokens(e["text"]+"\n") for e in section if e["args"] == ["update"])
            elapsed = section[-1]["end"] - section[0]["start"] if section else 0
            active = sum(e["end"]-e["start"] for e in section)
            done = bool(section and section[-1]["text"].endswith(" NEXT" if not index else " END"))
            yield dict(seat=seat, block=group, mode=mode, order=order, task=t,
                       input2=2*messages+intro+answered, output2=2*writes+end+asked,
                       extra2=asked+answered, update=update, again=actions["again"],
                       commands=len(section), edits=actions["edit"], errors=retries,
                       stale=stale, denied=denied, interval_ns=elapsed, desk_ns=active,
                       complete=int(done and final == DONE))
        assert not events
