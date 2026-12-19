"""Inputs and randomized pairs, separate from compiler and timing driver."""
from array import array
from hashlib import sha256
from random import Random
import sys

from versus_c.bits.check import expected
from versus_c.bits.words import OPS

DATA_SEED, SEED, ROUNDS = 191216, 191217, 40
MAX = 2**64 - 1
SHAPES = {"random": (65539, 128), "sparse": (65539, 128), "short": (7, 4096)}
EDGES = [0, 1, 63, 64, 65, 1<<63, MAX]


def inputs(seed=DATA_SEED):
    rng = Random(seed)
    for name, (n, _) in SHAPES.items():
        if name == "short":
            yield name, EDGES, [64, MAX, 63, 65, 1, 0, MAX-1]
            continue
        ks = EDGES + [rng.getrandbits(64) for _ in range(n-len(EDGES))]
        if name == "random":
            xs = [rng.getrandbits(64) for _ in range(n)]
        else:
            xs = [0 if i%2 else 1 << rng.randrange(64) for i in range(n)]
            rng.shuffle(xs)
        yield name, xs, ks


def files(name, xs, ks, folder=None):
    assert array("Q").itemsize == 8 and sys.byteorder == "little"
    answers = [array("Q") for _ in OPS]
    for x, k in zip(xs, ks, strict=True):
        for row, y in zip(answers, expected(x, k, 64), strict=True):
            row.append(y)
    a, b = array("Q", xs), array("Q", ks)
    for op, ys in zip(OPS, answers, strict=True):
        if folder:
            with (folder/(name+"_"+op)).open("xb") as f:
                for values in (a, b, ys):
                    values.tofile(f)
        yield dict(name=name, op=op, n=len(xs), x=sha256(a).hexdigest(),
                   k=sha256(b).hexdigest(), y=sha256(ys).hexdigest())


def make_inputs(folder=None):
    return [r for t, xs, ks in inputs() for r in files(t, xs, ks, folder)]


def comparisons():
    for op, arity in OPS.items():
        for other in ("c", "basic", "cpp", "rust", "go", "goose", "auto", "portable"):
            yield op, "c", other
        if arity == 1:
            yield op, "portable", "auto"
    yield "popcount", "c", "plain"
    yield "popcount", "plain", "auto"


def plan(pairs=None, rounds=ROUNDS, seed=SEED, *, shapes=SHAPES):
    rng = Random(seed)
    keys = [(op, a, b, shape) for op, a, b in (comparisons() if pairs is None else pairs)
            for shape in shapes]
    flips = {}
    for key in keys:
        choices = [0, 1]*(rounds//2)
        rng.shuffle(choices)
        flips[key] = choices
    for i in range(rounds):
        rng.shuffle(keys)
        for j, key in enumerate(keys):
            yield dict(round=i, position=j, op=key[0], a=key[1], b=key[2],
                       shape=key[3], flip=flips[key][i])
