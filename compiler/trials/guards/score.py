"""Reproduce the two-arm review from submitted Nova bodies and the sealed model."""
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.guards.oracle import REPAIRS, expected, probes
from trials.guards.play import CELLS, TASKS, bodies, handle, packet
from trials.rare import score

SEATS = score.SEATS.replace("mode paths", "mode reverse").replace(
    "paths_tokens", "summary_tokens read_tokens")
SCORES = score.SCORES.replace("mode paths", "mode reverse")


def resources(seat, events, mode, reverse):
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    tokens = lambda s: len(enc.encode(s))
    row = score.resources(seat, events, mode, reverse)
    assert row[score.SEATS.split().index("input_tokens")] <= 4096
    cost = tokens(events[0]["reply"]) - tokens(packet(mode, reverse, summaries=False))
    read = sum(tokens(r["reply"]) for r in events if r["args"][0] == "read")
    return [*row[:-1], cost, read]


def generate(logs):
    return score.evaluate(logs, HERE, CELLS, TASKS, bodies, handle, resources, probes, expected, REPAIRS)


def report(root):
    score.report(root, ("paths", "guards"), "reverse", len(CELLS)*len(TASKS))
    with (root/"scores.csv").open() as f:
        rows = list(csv.DictReader(f))
    print("mode reverse test_hits fixed good_release bad_release distinct_submissions")
    for mode in ("paths", "guards"):
        for reverse in ("0", "1", "both"):
            batch = [r for r in rows if r["mode"] == mode and reverse in (r["reverse"], "both")]
            texts = {tuple(r["sha256"] for r in batch if r["seat"] == k)
                     for k in {r["seat"] for r in batch}}
            print(mode, reverse, sum(r["assigned_ok"] == "0" for r in batch),
                  sum(r["initial_bad"] == r["final_ok"] == "1" for r in batch),
                  sum(r["approved"] == r["final_ok"] == "1" for r in batch),
                  sum(r["approved"] == "1" and r["final_ok"] == "0" for r in batch), len(texts))


if __name__ == "__main__":
    score.main(HERE, CELLS, generate, report, SEATS, SCORES)
