"""Post-hoc sensitivity of the supplied patches to the choice of three archive probes."""
import sys
from math import comb
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from trials.audit.play import TASKS, FIXED, bodies
from trials.engine import run
from trials.tasks import render


def differences(name, domain):
    old, new = bodies(name, False), bodies(name)
    baseline = run(render(old), list(old), [("archive", x, 0) for x in domain])
    values = {x: got for _, x, _, got in baseline["fail"]}
    changed = run(render(new), list(new), [("archive", x, values.get(x, 0)) for x in domain])
    return {x for _, x, _, _ in changed["fail"]}


def count_both(a, b, n):
    def missed(s):
        return comb(n - len(s), 3)
    return comb(n, 3) - missed(a) - missed(b) + missed(a | b)


if __name__ == "__main__":
    n = 256
    total = comb(n, 3)
    broken = []
    for name in TASKS:
        diff = differences(name, range(n))
        hits = total - comb(n - len(diff), 3)
        print(name, len(diff), "changed inputs;", hits, "/", total, f"triples ({hits/total:.2%})",
              "fixed witnesses", sorted(diff.intersection(FIXED)))
        if diff:
            broken.append(diff)
    a, b = broken
    both = count_both(a, b, n)
    print("both with same triple", both, "/", total, f"({both/total:.2%})")
