"""Descriptive decomposition only. Keep the actual grades and program texts."""
import tiktoken
from statistics import median

import native
import score
import terminal
from trials.pick.measure import REPS
from versus_c.calls.measure import read


def explain(rows):
    encoder = tiktoken.get_encoding("o200k_base")
    def count(value):
        return len(encoder.encode_ordinary(value))

    card = {m: count(terminal.card(m, True)) - count(terminal.card(m, False))
            for m in score.TASKS}
    print("extra instructions", card)
    by_key = {}
    for seat, _, m, log, _ in score.sessions():
        for r in log:
            if r["args"][0] != "focus" or r["text"] == terminal.DENIED:
                continue
            keys = r["args"][1:]
            current = count(r["text"])
            single = count(terminal.lookup(m, ["read", *keys]))
            print(seat, m, keys, "returned", current, "ordinary read", single)
            key = seat, m
            by_key[key] = by_key.get(key, 0) + current - single

    for name, group, _ in score.scenarios(rows):
        extra = sum(r["charged"] * (1 if r["access"] else -1) for r in group)
        cards = sum(card[r["task"]] for r in group if r["access"])
        reads = sum(by_key.get((r["seat"], r["task"]), 0) for r in group)
        print(name, "extra charged", extra, "cards", cards,
              "lookup responses", reads, "remaining", extra - cards - reads)

    for folder in native.SERIES:
        data = read(score.ROOT / folder / "timing.csv")
        print(folder, "time per array (us), build ms, bytes")
        for build in read(score.ROOT / folder / "builds.csv"):
            name = build["name"]
            times = [median(int(r["ns_app"]) / REPS / 1000 for r in data
                            if r["name"] == name and r["order"] == order) for order in native.ORDERS]
            print(name, *(round(v, 2) for v in times), round(int(build["ns"]) / 1e6, 1), build["size"])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    rows = [r for r, _ in score.records()]
    explain(rows)
