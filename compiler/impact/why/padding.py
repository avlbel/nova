"""What does uneven caller coverage cost? Keep the external contract explicit."""

from functools import partial
from pathlib import Path
from random import Random
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.why.measure import HERE, PEERS, LOOP, ORDERS, LIMIT, fail, reference
from trials.hints.measure import Kernel, metrics
from trials.repair.native import invoke
from versus_c.calls.measure import read
from versus_c.residue.series import Case, Study

TASKS = {"tile": (16, 24575), "stride": (24, 28671)}
SEED = 191271
SHIFT = 32768
MODES = ("wide", "exact", "padded", "input")


def modulus(d, hi, mode, shift=SHIFT, limit=LIMIT):
    if any(type(n) is not int for n in (d, hi, shift, limit)) or not (
        1 <= d <= limit and 0 <= hi <= limit and 0 <= shift <= limit
    ):
        raise ValueError("invalid constants")
    if mode == "wide":
        return None
    if mode not in MODES:
        raise ValueError("invalid projection")
    last = hi if mode == "input" else hi // d
    n = last + 1 if mode == "exact" else 1 << last.bit_length()
    largest = (n - 1) // d if mode == "input" else n - 1
    if n > limit or largest * d + shift > limit:
        raise ValueError("cannot bound the expression in this word")
    return n


def text(d, hi, mode):
    n = modulus(d, hi, mode)
    lhs = f"x % {n}" if mode == "input" else "x"
    suffix = f" % {n}" if mode in ("exact", "padded") else ""
    expr = f"{SHIFT} + {lhs} / {d}{suffix} * {d}"
    return "fn rule(x: usize) -> usize {\nreturn " + expr + "\n}\n" + LOOP


def expected(d, x):
    return SHIFT + x - x % d


def verify(d, hi, exe, kernel):
    for xs in ([], [0], [1], [hi], [d - 1, d, d + 1, hi - 1, hi], list(range(hi + 1))):
        assert invoke(exe, xs)[0] == [expected(d, x) for x in xs]
    if not kernel.mode.startswith("nova_"):
        return
    mode = kernel.mode[5:]
    n = modulus(d, hi, mode)
    if mode == "wide":
        assert invoke(exe, [hi + 1])[0] == [expected(d, hi + 1)]
        fail(exe, [0, LIMIT], "2:8: Nova trap: overflow")
    else:
        xs = [hi + 1, LIMIT]
        outputs = [expected(d, x % n if mode == "input" else x % (d * n)) for x in xs]
        assert invoke(exe, xs)[0] == outputs


def vectors(rng, d, hi):
    forced = {0, 1, d - 1, d, d + 1, hi - 1, hi, 16383, 16384}
    xs = sorted(forced) + rng.sample(
        [x for x in range(hi + 1) if x not in forced], 4096 - len(forced)
    )
    chunks = [rng.sample(xs, len(xs)) for _ in range(8)]
    all_values = sum(chunks, [])
    return dict(zip(ORDERS, (chunks[0] * 8, all_values, sorted(all_values)), strict=True))


def suite():
    cases = {}
    rng = Random(SEED)
    for task, (d, hi) in TASKS.items():
        formula = "32768 + (x & 32752)" if d == 16 else "32768 + (x / 24) * 24"
        kernels = {key: Kernel(reference(task, key, formula), key) for key in ("c", *PEERS)}
        for mode in MODES:
            name = "nova_" + mode
            kernels[name] = Kernel(text(d, hi, mode), name)
        pairs = tuple(("c", key) for key in kernels)
        samples = {
            o: (xs, [expected(d, x) for x in xs], 4096) for o, xs in vectors(rng, d, hi).items()
        }
        cases[task] = Case(kernels, samples, pairs, partial(verify, d, hi))
    return Study(cases, SEED, 30)


def summary(root):
    metrics(suite(), root)
    records = read(root / "builds.csv")
    print("mode builds median_ms min_bytes max_bytes")
    for mode in sorted(set(r["mode"] for r in records)):
        rows = [r for r in records if r["mode"] == mode]
        sizes = [int(r["size"]) for r in rows]
        print(
            mode,
            len(rows),
            round(median(int(r["ns"]) for r in rows) / 1e6, 2),
            min(sizes),
            max(sizes),
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if len(sys.argv) == 1:
        summary(HERE / "padding")
    else:
        suite().cli(HERE / "padding")
