"""Reapply archived Queue edits and compare every available source in memory."""
from collections import defaultdict
import json
import sys

from verify_hint import RETRY, rejection, stock
from hint import build

sys.path.insert(0, str(RETRY / "syntax"))
from retry_if import DIAG, REJECT, SEATS, explicit
from cards import digest, edit, source
from desk import read_log
from reader import tokens
from records import table


def submissions(root, seats):
    rows = defaultdict(list)
    for row in table(root / "checks/attempts.csv"):
        if row["seat"] in seats:
            rows[row["seat"]].append(row)
    assert rows.keys() == set(seats)
    for seat in seats:
        edits = [e for e in read_log(root / "live", seat) if e["args"][0] == "edit"]
        for event, row in zip(edits, rows[seat], strict=True):
            if row.get("task", "Q") == "Q":
                yield event, row


def accepted(text):
    tree, c = stock(text)
    other, result = build(text, "hint", with_tree=True)
    assert vars(tree) == vars(other) and c.encode() == result.encode()
    return digest(c.encode())


def refused(text):
    old = rejection(stock, text)
    code, pos, message, related = old
    assert f"{code} {pos} {message}" == REJECT and related == ()
    # Independent check of the actual offending line in these archived submissions.
    assert text.splitlines()[58].startswith(" " * 16 + "} else if ")
    new = rejection(build, text, "hint")
    assert new == (code, pos, message + "\nelse { if … { … } }", related)
    return f"{code} {pos} {new[2]}"


def series(root, seats, history=None):
    seen = set()
    before = after = admitted = 0
    formats, observed, replay_only = {}, {}, []
    for event, row in submissions(root, seats):
        seat, block = row["seat"], int(row["block"])
        first = row["phase"] == "first" and row["attempt"] == "1"
        assert (block == -1) == (row["phase"] == "first")
        raw = source("Q", block)
        try:
            changed = edit("Q", raw, event["args"][1])
        except ValueError as exc:
            assert first and event["verdict"] is None and not row["sha"] and not row["c"]
            assert row["verdict"] == "формат " + str(exc)
            assert event["text"] == "Ошибка 1/3. " + row["verdict"]
            formats[seat] = row["verdict"]
            continue

        sha = digest(changed)
        assert sha == row["sha"] and event["verdict"] == row["verdict"]
        seen.add((block, sha))
        before += block == -1
        after += block != -1
        text = changed.decode()
        base = row.get("base", row["verdict"])
        if base == "ok":
            c = accepted(text)
            assert row["verdict"] == "ok" and row.get("c", c) == c
            if history and block == -1:
                assert sha == history[seat]["module_sha256"][2]
                assert c == history[seat]["generated_c_sha256"][1]
            admitted += 1
            continue

        assert first and base == REJECT
        verdict = refused(text)
        if history:
            # A historical control generated separately from the participants' edits.
            control = explicit(text)
            assert [sha, digest(control.encode())] == history[seat]["module_sha256"][:2]
            assert accepted(control) == history[seat]["generated_c_sha256"][0]
        if event["verdict"] == "ok":
            assert row["mode"] == "elseif"
            replay_only.append(seat)
        else:
            assert event["verdict"] == REJECT and event["text"] == DIAG
            original = event["text"] + "\n"
            trial = "Ошибка 1/3. " + verdict + "\n"
            assert trial == original + "else { if … { … } }\n"
            old, new = tokens(original), tokens(trial)
            assert new - old <= 8
            observed[seat] = dict(base=old, hint=new, added=new-old)

    assert before + after == admitted + len(observed) + len(replay_only)
    assert after == len(seats)
    return dict(pre_update=before, post_update=after, distinct_sources=len(seen),
                same_tree_and_c=admitted, recorded_rejections_o200k=observed,
                rejections_only_in_replay=replay_only, patch_errors=formats)


def report():
    history = json.loads((RETRY / "syntax/results.json").read_text())["pairs"]
    assert [row["seat"] for row in history] == list(SEATS)
    branches = RETRY / "branches"
    return dict(
        queue_390=series(RETRY, SEATS, {row["seat"]: row for row in history}),
        explicit_controls_390=len(history),
        branches=series(branches, [f"q{i:02d}" for i in range(36)]),
        repeat=series(branches / "repeat", [f"r{i:02d}" for i in range(36)]),
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    print(json.dumps(report(), ensure_ascii=False, indent=2))
