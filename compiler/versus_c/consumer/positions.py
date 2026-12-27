"""Recompute the packets by position instead of stepping through array sweeps."""
from csv import DictReader
from hashlib import sha256
from pathlib import Path
from random import Random
from struct import pack


def digest(xs):
    return sha256(pack(f"<{len(xs)}Q", *xs)).hexdigest()


def per_index(xs, func, reps):
    # For index p, the only changes are at times p, p+n, p+2*n...
    assert reps > 0
    n = len(xs)
    final, dst, score = [], [], 0
    for p, x in enumerate(xs):
        last = -1
        for t in range(p, reps, n):
            value = func(x)
            score += value+n
            x = 65537*value+t
            last = t
        final.append(x)
        dst.append(value if last == reps-1 else func(x))
    return score, final, dst


def invoice(x):
    subtotal = (x%65536)*(x//65536%512)
    d = x//33554432%512
    net = max(0, subtotal-d)
    return net + (net*7+50)//100


FORMULAS = {
    "level": lambda x: ((x&65535)*10000+32767)//65535,
    "hours": lambda x: -(-(x&16777215)//3600),
    "invoice": invoice,
    "rgb": lambda x: (299*(x%256)+587*((x>>8)%256)+114*((x>>16)%256)+500)//1000,
    "branch": lambda x: x%31+1+8*(x%113 == 17),
}


def audit(name, seed):
    rng = Random(seed)
    last_n = None
    grouped = {}
    with (Path(__file__).parent / name / "inputs.csv").open() as f:
        rows = list(DictReader(f))
    assert len(rows) == 55
    for row in rows:
        n, reps = int(row["n"]), int(row["reps"])
        if n != last_n:
            fresh = [rng.getrandbits(64) for _ in range(n)]
            last_n = n
        xs = sorted(fresh) if row["order"] == "sorted" else fresh
        assert digest([n, reps]+xs) == row["data"]
        task = row["task"]
        fn = FORMULAS[task]
        check = per_index(xs, fn, 5)[0]
        score, final, dst = per_index(xs, fn, reps)
        assert digest([check, score]+final+dst) == row["output"]
        if row["order"] == "sorted":
            src0, dst0 = grouped[n, task]
            print(n, task, "same words", sum(x == y for x, y in zip(final, src0)),
                  sum(x == y for x, y in zip(dst, dst0)))
        else:
            grouped[n, task] = final, dst
    print(name, len(rows), "ok")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    audit("first", 201713)
    audit("repeat", 201714)
