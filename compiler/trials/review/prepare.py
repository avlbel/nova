"""Generate review packets independently of the closed model."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.audit import change, verify
from impact.witness import probe
from trials.review.play import HERE, TASKS, packet


def reports(tasks=TASKS):
    records = {}
    for mode in ("short", "full"):
        start = perf_counter_ns()
        rows = {}
        for name, task in tasks.items():
            raw = task.sources()
            if mode == "short":
                _, result = probe.inspect(*raw, method="split", execute=True, budget=8)
            elif task.change:
                _, result = change.check(raw, task.change, run=True)
            else:
                _, result = verify.inspect(*raw, run=True)
            rows[name] = {k: v for k, v in result.items() if k not in
                          ("sources", "domain", "target", "entry", "budget", "processes",
                           "limit", "method", "batches", "expected", "predicted")}
        records[mode] = rows
        print(mode, perf_counter_ns()-start, "ns", file=sys.stderr)
    return json.dumps(records, ensure_ascii=False, indent=2)+"\n"


def digest():
    return sha256(packet(False).encode()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", type=Path)
    args = parser.parse_args()
    print("packet", digest())
    output = reports()
    if args.write:
        with args.write.open("x") as f:
            f.write(output)
    elif output != (HERE/"reports.json").read_text():
        raise SystemExit("different reports")
    else:
        print("reports verified")
