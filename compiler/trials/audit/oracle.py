"""Independent expected results of the four supplied patch reviews."""
import random


def probes(name):
    rng = random.Random(89013)
    for x in list(range(5000, 9000)) + [2**64-1-i for i in range(90)] + [rng.getrandbits(64) for _ in range(256)]:
        if name == "quay":
            yield x, 1 + 2 * (x % 100 >= 70), 200 + (x % 100 >= 80)
        elif name == "loom":
            yield x, 1 + x % 10, (x >> 3) & 15
        elif name == "kiln":
            yield x, x >> 4, 100 + (x >> 5) % 5 if x % 4 == 3 else 0
        elif name == "lab":
            yield x, int(x % 60 < 10), 30 if x % 60 >= 30 else 1
        else:
            raise ValueError(name)


def repair(name):
    return {"quay": {"label": "if x % 100 >= 80 { return 1 }\nreturn 0"},
            "kiln": {"label": "return (x / 32) % 5"}}.get(name, {})
