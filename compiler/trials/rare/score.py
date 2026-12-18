"""Replay the rare-review study. Default mode only reads the published tables."""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.engine import run
from trials.rare.oracle import REPAIRS, expected, probes
from trials.rare.play import CELLS, TASKS, bodies, handle
from trials.score import table, transcript
from trials.tasks import render

SEATS = ("seat mode paths commands read seconds author_s feedback_s review_s input_bytes "
         "output_bytes input_tokens output_tokens contract_tokens paths_tokens")
SCORES = ("seat task mode paths read n excluded initial_bad mismatches public_ok assigned_ok "
          "verdict edited final_ok clean_ok approved sha256")


def replay(events, mode, paths, handler=handle):
    assert events[0]["args"] == ["start"] and events[0]["end"] == 0
    assert len(events) <= 6 and events[-1]["args"] == ["final"]
    history = []
    for row in events:
        assert row["ok"] and row["start"] <= row["end"] <= 240*10**9
        if history:
            assert history[-1]["end"] <= row["start"]
        data = json.loads(row["raw"]) if row["raw"] else None
        assert handler(history, mode, paths, row["args"], data) == row["reply"]
        history.append(dict(row, data=data))
    return history[1]["data"] or {}, history[-1]["data"]


def resources(seat, events, mode, paths):
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    tokens = lambda s: len(enc.encode(s))
    sent = [" ".join(r["args"])+"\n"+r["raw"] for r in events]
    received = [r["reply"] for r in events]
    reads = [r["args"][1] for r in events if r["args"][0] == "read"]
    event = events[1]
    prefix, data = event["reply"].rsplit("\n", 1)
    report = json.loads(data)
    plain = {k: {field: v for field, v in info.items() if field != "paths"}
             for k, info in report.items()}
    cost = tokens(event["reply"]) - tokens(prefix + "\n" + json.dumps(plain))
    return [seat, mode, int(paths), len(events), "+".join(reads), events[-1]["end"]/1e9,
            event["start"]/1e9 if mode != "local" else "",
            (event["end"]-event["start"])/1e9, (events[-1]["end"]-event["end"])/1e9,
            sum(len(v.encode()) for v in received), sum(len(v.encode()) for v in sent),
            sum(map(tokens, received)), sum(map(tokens, sent)), tokens(event["raw"]), cost]


def generate(logs):
    return evaluate(logs, HERE, CELLS, TASKS, bodies, handle, resources, probes, expected, REPAIRS)


def evaluate(logs, here, cells, tasks, source, handler, stats, inputs, model, repairs):
    assert set(logs) == set(cells)
    assert hashlib.sha256((here/"oracle.py").read_bytes()).hexdigest() == (here/"oracle.sha256").read_text().split()[0]
    records, scores, answers, reports = [], [], {}, {}
    for seat, (mode, paths) in cells.items():
        events = logs[seat]
        answers[seat] = replay(events, mode, paths, handler)
        reports[seat] = json.loads(events[1]["reply"].splitlines()[-1])
        records.append(stats(seat, events, mode, paths))
    xs = inputs()
    for name in tasks:
        public_x, public_y = tasks[name][-1]
        assert public_x not in xs and public_y == model(name, public_x)[0]
        hidden = [(fn, x, y) for x in xs for fn, y in zip(("live", "legacy"), model(name, x))]
        chosen = {x for c, _ in answers.values() for x in c.get(name, [])}
        clean = [p for p in hidden if p[1] not in chosen]
        proposed = source(name)
        names = list(proposed)
        original = render(source(name, False))
        old = run(original, names, hidden)["fail"]
        assert {f for f, *_ in old} == {"live"}
        assert run(render(proposed), names, [("live", public_x, public_y)]) == {"fail": []}
        failures = run(render(proposed), names, hidden)["fail"]
        assert all(f == "legacy" for f, *_ in failures)
        assert bool(failures) == (name in repairs)
        assert run(render(proposed | repairs.get(name, {})), names, hidden) == {"fail": []}
        # Verify the union of author-selected expectations against the independent specification.
        assert run(original, names, [("legacy", x, model(name, x)[1]) for x in sorted(chosen)]) == {"fail": []}
        cache = {}
        for seat, (mode, paths) in cells.items():
            _, final = answers[seat]
            code = render(proposed | final["patch"].get(name, {}))
            if code not in cache:
                cache[code] = [int(run(code, names, cases) == {"fail": []}) for cases in (hidden, clean)]
            passed = int(not reports[seat][name]["fail"])
            read = any(r["args"] == ["read", name] for r in logs[seat])
            scores.append([seat, name, mode, int(paths), int(read), len(xs), len(chosen.intersection(xs)),
                           int(bool(failures)), len(failures), 1, passed, final["verdict"][name],
                           int(code != render(proposed)), *cache[code], int(name in final["accept"]),
                           hashlib.sha256(code.encode()).hexdigest()])
    return records, scores


def report(root, modes=("local", "before", "after"), factor="paths", count=72):
    with (root/"seats.csv").open() as f:
        seats = list(csv.DictReader(f))
    with (root/"scores.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(seats) == 12 and len(rows) == count
    print("group n bad test_hits bad_pass/test_pass detected repaired false_alarm edited_safe unknown final_ok good_release bad_release held_good")
    for field in ("mode", factor, "task", "seat"):
        for value in dict.fromkeys(r[field] for r in rows):
            batch = [r for r in rows if r[field] == value]
            bad = [r for r in batch if r["initial_bad"] == "1"]
            safe = [r for r in batch if r["initial_bad"] == "0"]
            passed = [r for r in batch if r["assigned_ok"] == "1"]
            correct = [r for r in batch if r["final_ok"] == "1"]
            released = [r for r in batch if r["approved"] == "1"]
            print(value, len(batch), len(bad), sum(r not in passed for r in bad),
                  f"{sum(r in passed for r in bad)}/{len(passed)}",
                  sum(r["verdict"] == "bad" for r in bad), sum(r in correct for r in bad),
                  sum(r["verdict"] == "bad" for r in safe), sum(int(r["edited"]) for r in safe),
                  sum(r["verdict"] == "unknown" for r in batch), len(correct),
                  sum(r in correct for r in released), sum(r not in correct for r in released),
                  sum(r not in released for r in correct))
    for mode in modes:
        group = [s for s in seats if s["mode"] == mode]
        print(mode, "medians", {k: round(median(float(s[k]) for s in group), 3)
                               for k in ("seconds", "author_s", "review_s", "input_tokens",
                                         "output_tokens", "contract_tokens") if group[0][k]})


def main(here, cells, build, show, seat_fields, score_fields):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--collect", type=Path, help="directory with A.jsonl through L.jsonl")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    root = args.out or here
    if args.collect:
        if not args.out:
            parser.error("--collect requires --out")
        root.mkdir()
        logs = {k: transcript(args.collect / (k+".jsonl")) for k in cells}
        (root/"sessions.json").write_text(json.dumps(logs, indent=2, ensure_ascii=False)+"\n")
    if args.collect or args.verify:
        records, scores = build(json.loads((root/"sessions.json").read_text()))
        table(root/"seats.csv", seat_fields, records, args.collect)
        table(root/"scores.csv", score_fields, scores, args.collect)
    show(root)


if __name__ == "__main__":
    main(HERE, CELLS, generate, report, SEATS, SCORES)
