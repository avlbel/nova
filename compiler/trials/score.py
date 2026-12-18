"""Replay real submissions. Never invoke an agent or modify saved answers."""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from trials.engine import observe
from trials.oracle import inputs, expected, reference
from trials.play import CELLS, FIXED, apply_patch, handle
from trials.tasks import TASKS, source

SEATS = "seat mode paths commands read seconds first_s contract_gap_s input_bytes output_bytes input_tokens output_tokens contract_tokens paths_tokens"
SCORES = "seat task version sha256 n public_ok assigned_ok hidden_ok clean_ok approved"


def transcript(path):
    events = [json.loads(line) for line in path.read_text().splitlines()]
    epoch = events[0]["end"]
    return [dict(start=r["start"]-epoch, end=r["end"]-epoch, args=r["args"],
                 raw=r["raw"], reply=r["reply"], ok=r["ok"]) for r in events]


def check_log(events, mode, paths, replay, handler=handle):
    history = []
    assert len(events) <= 6 and events[0]["args"] == ["start"] and events[-1]["args"] == ["final"]
    for row in events:
        assert row["ok"] and row["start"] <= row["end"] <= 240*10**9
        if history:
            assert history[-1]["end"] <= row["start"]
        data = json.loads(row["raw"]) if row["raw"] else None
        if replay:
            assert handler(history, mode, paths, row["args"], data) == row["reply"]
        history.append(dict(row, data=data))
    done = {r["args"][0]: r["data"] for r in history}
    if "check" in done:
        assert (mode == "self") == (done["check"] is not None)
    else:
        assert (mode == "self") == ("contract" in done)
    return done


def stats(seat, events, mode, paths, fixed=FIXED, stage="first"):
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    tokens = lambda s: len(enc.encode(s))
    sent = [" ".join(r["args"])+"\n"+r["raw"] for r in events]
    received = [r["reply"] for r in events]
    reads = [r["args"][1] for r in events if r["args"][0] == "read"]
    i = next(i for i, r in enumerate(events) if r["args"][0] == stage)
    gap, cost = 0, 0
    if mode == "self":
        j = next(j for j, r in enumerate(events) if r["args"][0] in ("contract", "check"))
        gap = (events[j]["start"] - events[j-1]["end"])/1e9
        cost = tokens(events[j]["raw"])
    elif mode == "fixed":
        cost = tokens(json.dumps(fixed))
    base = {k: {f: v for f, v in info.items() if f != "paths"}
            for k, info in json.loads(received[i]).items()}
    extra = tokens(received[i]) - tokens(json.dumps(base))
    return [seat, mode, int(paths), len(events), "+".join(reads), events[-1]["end"]/1e9,
            events[i]["start"]/1e9, gap, sum(len(v.encode()) for v in received),
            sum(len(v.encode()) for v in sent), sum(map(tokens, received)),
            sum(map(tokens, sent)), cost, extra]


def generate(logs):
    assert hashlib.sha256((HERE/"oracle.py").read_bytes()).hexdigest() == (HERE/"oracle.sha256").read_text().split()[0]
    contracts, records, scores = {}, [], []
    for seat, (mode, paths) in CELLS.items():
        events = logs[seat]
        done = check_log(events, mode, paths, True)
        records.append(stats(seat, events, mode, paths))
        contracts[seat] = FIXED if mode == "fixed" else done.get("contract", {})
    for task, (_, _, _, basic) in TASKS.items():
        # Secondary sensitivity check drops every x guessed by either self-contract.
        guessed = {x for c in contracts.values() for _, x, _ in c.get(task, [])}
        hidden = [(fn, x, y) for x in inputs(task) for fn, y in expected(task, x).items()]
        assert not {x for _, x, _ in basic + FIXED[task]} & set(inputs(task))
        assert all(expected(task, x)[fn] == y for c in contracts.values()
                   for fn, x, y in c.get(task, []))
        assert observe(task, {}, hidden)["fail"]
        assert observe(task, reference()[task], hidden) == {"fail": []}
        for seat, (mode, paths) in CELLS.items():
            done = check_log(logs[seat], mode, paths, False)
            first = apply_patch({}, done["first"])
            final = apply_patch(first, done["final"]["patch"])
            for phase, edits in (("first", first[task]), ("final", final[task])):
                extra = contracts[seat].get(task, [])
                passed = lambda p: int(observe(task, edits, p) == {"fail": []})
                digest = hashlib.sha256(source(task, edits).encode()).hexdigest()
                scores.append([seat, task, phase, digest, len(hidden), passed(basic),
                               passed(basic + list(extra)), passed(hidden),
                               passed([p for p in hidden if p[1] not in guessed]),
                               "-" if phase == "first" else int(task in done["final"]["accept"])])
    return records, scores


def table(path, columns, rows, write):
    if write:
        with path.open("x", newline="") as out:
            w = csv.writer(out, lineterminator="\n")
            w.writerow(columns.split())
            w.writerows(rows)
    with path.open() as f:
        assert list(csv.reader(f)) == [columns.split()] + [list(map(str, row)) for row in rows]


def report(root):
    with (root/"seats.csv").open() as f:
        seats = list(csv.DictReader(f))
    with (root/"scores.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 48 and len(seats) == 6
    for s in seats:
        batch = [r for r in rows if r["seat"] == s["seat"]]
        print(s["seat"], s["mode"], s["paths"], *[
            sum(int(r["hidden_ok"]) for r in batch if r["version"] == stage)
            for stage in ("first", "final")], s["seconds"], s["input_tokens"], s["output_tokens"])
    for k in TASKS:
        versions = {r["sha256"] for r in rows if r["task"] == k and r["version"] == "first"}
        print(k, "distinct first texts", len(versions))
    for phase in ("first", "final"):
        batch = [r for r in rows if r["version"] == phase]
        print(phase, "observations", sum(int(r["n"]) for r in batch))
        for key in ("public_ok", "assigned_ok", "approved"):
            group = [r for r in batch if r[key] == "1"]
            if group:
                print(key, "false accepts", sum(r["hidden_ok"] == "0" for r in group), "/", len(group))


def main(here, cells, generate, report, seats, columns):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path, help="directory with A.jsonl through F.jsonl")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = args.out or here
    if args.collect:
        if not args.out:
            parser.error("--collect requires --out")
        root.mkdir()
        logs = {k: transcript(args.collect / (k+".jsonl")) for k in cells}
        (root/"sessions.json").write_text(json.dumps(logs, indent=2, ensure_ascii=False)+"\n")
    if args.collect or args.verify:
        records, scores = generate(json.loads((root/"sessions.json").read_text()))
        table(root/"seats.csv", seats, records, args.collect)
        table(root/"scores.csv", columns, scores, args.collect)
    report(root)


if __name__ == "__main__":
    main(HERE, CELLS, generate, report, SEATS, SCORES)
