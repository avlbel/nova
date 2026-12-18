"""Verify review classifications and run the actual final sources against the sealed oracle."""
import csv
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from trials.audit.oracle import probes, repair
from trials.audit.play import CELLS, TASKS, FIXED, bodies, handle
from trials.engine import run
from trials.score import check_log, stats, main, SEATS
from trials.tasks import render

COLUMNS = ("seat task n public_ok assigned_ok initial_bad mismatches verdict edited "
           "final_ok clean_ok approved sha256")


def generate(logs):
    assert hashlib.sha256((HERE/"oracle.py").read_bytes()).hexdigest() == (HERE/"oracle.sha256").read_text().split()[0]
    records, scores, answers, reports = [], [], {}, {}
    for seat, (mode, paths) in CELLS.items():
        events = logs[seat]
        answers[seat] = check_log(events, mode, paths, True, handle)
        reports[seat] = json.loads(events[1]["reply"])
        records.append(stats(seat, events, mode, paths, FIXED, "check"))
    for name in TASKS:
        hidden = [(fn, x, y) for x, v, a in probes(name) for fn, y in (("view", v), ("archive", a))]
        public_x, public_y = TASKS[name][-1]
        assert not {public_x, *FIXED} & {x for _, x, _ in hidden}
        chosen = {x for d in answers.values() if d["check"] for x in d["check"][name]}
        clean = [p for p in hidden if p[1] not in chosen]
        proposed = bodies(name)
        names = list(proposed)
        old_fail = run(render(bodies(name, False)), names, hidden)["fail"]
        assert {f for f, *_ in old_fail} == {"view"}
        assert run(render(proposed), names, [("view", public_x, public_y)]) == {"fail": []}
        failures = run(render(proposed), names, hidden)["fail"]
        assert all(f == "archive" for f, *_ in failures)
        assert bool(failures) == bool(repair(name))
        assert run(render(proposed | repair(name)), names, hidden) == {"fail": []}
        for seat, data in answers.items():
            final = data["final"]
            code = render(proposed | final["patch"].get(name, {}))
            passed = int(not reports[seat][name]["fail"])
            scores.append([seat, name, len(hidden), 1, passed, int(bool(failures)), len(failures),
                           final["verdict"][name], int(code != render(proposed)),
                           int(run(code, names, hidden) == {"fail": []}),
                           int(run(code, names, clean) == {"fail": []}),
                           int(name in final["accept"]), hashlib.sha256(code.encode()).hexdigest()])
    return records, scores


def report(root):
    with (root/"scores.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 24
    print("seat mode paths | missed/test-pass detected/bad false-alarm unknown edited-safe final-ok approved bad-approved")
    for seat, (mode, paths) in CELLS.items():
        batch = [r for r in rows if r["seat"] == seat]
        bad = [r for r in batch if int(r["initial_bad"])]
        passed = [r for r in batch if int(r["assigned_ok"])]
        safe = [r for r in batch if not int(r["initial_bad"])]
        released = [r for r in batch if int(r["approved"])]
        print(seat, mode, int(paths), "|",
              f"{sum(r in bad for r in passed)}/{len(passed)}",
              f"{sum(r['verdict']=='bad' for r in bad)}/{len(bad)}",
              sum(r["verdict"] == "bad" for r in safe),
              sum(r["verdict"] == "unknown" for r in batch),
              sum(int(r["edited"]) for r in safe),
              sum(int(r["final_ok"]) for r in batch), len(released),
              sum(not int(r["final_ok"]) for r in released))


if __name__ == "__main__":
    main(HERE, CELLS, generate, report, SEATS.replace("first_s", "check_s"), COLUMNS)
