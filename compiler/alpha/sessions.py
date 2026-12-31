"""Count distinct seats within each Alpha trial using its own hidden verdicts."""
import json
from pathlib import Path
import subprocess as sp
import sys


HERE = Path(__file__).resolve().parent
TRIALS = (
    ("A5", "clients", "score"),
    ("A8", "library", "prices"),
    ("A11", "fix", "prices"),
    ("A11.2", "fix", "visible_price"),
    ("A13", "intent", "evaluate"),
)

# Each trial has its own local modules and definition of success. Reuse its
# original join in a separate interpreter. No re-execution of submitted code.
READ = """
import importlib, json, sys
rows = list(importlib.import_module(sys.argv[1]).joined())
def project(row):
    if "input" in row:
        tokens = row["input"] + row["output"]
    else:
        tokens = row["incoming"] + row["outgoing"]
    return row["seat"], row["mode"], row["first_ok"], row["final_ok"], tokens
print(json.dumps([project(r) for r in rows]))
"""


def report():
    total = first = final = 0
    print("trial mode seats first_ok final_ok visible_tokens per_correct")
    for trial, folder, module in TRIALS:
        raw = sp.check_output([sys.executable, "-EBS", "-c", READ, module],
                              cwd=HERE / folder, timeout=60)
        rows = json.loads(raw)
        assert rows and len({r[0] for r in rows}) == len(rows)
        for mode in sorted({r[1] for r in rows}):
            arm = [r for r in rows if r[1] == mode]
            a, b, tokens = (sum(r[j] for r in arm) for j in (2, 3, 4))
            price = f"{tokens/b:.2f}" if b else "-"
            print(trial, mode, len(arm), a, b, tokens, price)
            total += len(arm)
            first += a
            final += b
    print("total", total, first, final)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    report()
