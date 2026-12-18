"""Independent expected results, revealed after all sessions closed."""
import random


def probes():
    rng = random.Random(20263103)
    return list(dict.fromkeys([0] + list(range(1000000, 1008192)) +
                              [2**64 - 1 - i for i in range(2048)] +
                              [rng.getrandbits(64) for _ in range(512)]))


def expected(name, x):
    if name == "arch":
        q, r = divmod(x, 80)
        return r + (r == 23), 10 + r if q % 7 == 5 else 900
    if name == "bay":
        v = x % 48
        return v + 16 * (v == 9), 40 + (x & 7)
    if name == "coil":
        q, r = divmod(x, 40)
        return r + 4 * (r == 11), 100 + r if q % 9 == 6 else x & 3
    if name == "drum":
        v = x % 90
        return v + (v == 72), 300 + x % 60
    if name == "elm":
        v = x % 120
        return int(v >= 82), 33 if v <= 60 else 30
    if name == "flint":
        q, r = divmod(x, 96)
        old = int(r >= 54) if q % 3 == 1 else 2
        return int(r >= 53), old if q % 5 == 4 else 20
    if name == "glow":
        v = x % 52
        return v + (v == 19), (x >> 3) & 31
    if name == "hull":
        v = x % 72
        return v + 5 * (v == 17), 500 + x % 216 // 3
    raise KeyError(name)


REPAIRS = {
    "arch": {"link": "return x % 80"},
    "coil": {"link": "return x % 40"},
    "flint": {"link": "if (x / 96) % 3 != 1 { return 2 }\nif x % 96 >= 54 { return 1 }\nreturn 0"},
    "hull": {"link": "return (x / 3) % 72"},
}
