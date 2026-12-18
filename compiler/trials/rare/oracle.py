"""Independent finite specification, revealed after submissions."""
import random


def probes():
    rng = random.Random(456902)
    return list(dict.fromkeys([0] + list(range(1048576, 1052672)) +
                              [2**64 - 1 - i for i in range(1024)] +
                              [rng.getrandbits(64) for _ in range(512)]))


def expected(name, x):
    if name == "jet":
        level = (x >> 7) & 7
        return 2 * (level + ((x & 1023) == 731)), 50 + level
    if name == "dune":
        return 1 + (x & 255) + 256 * ((x & 255) == 0), x & 15
    if name == "reef":
        return 10 + ((x & 511) >= 318), 7 + ((x & 511) >= 319) if x & 512 else 3
    if name == "mesa":
        return (x & 2047) if (x & 2047) != 1613 else 1614, (x >> 4) & 63
    if name == "pine":
        return 8 + ((x & 1023) >= 601), 91 if (x & 1023) >= 700 else 4
    if name == "ford":
        return 3 * (1 + ((x - 1) & 63)), 80 if (x & 1023) == 0 else 6
    raise KeyError(name)


REPAIRS = {
    "jet": {"link": "return (x / 128) % 8"},
    "reef": {"link": "if x % 512 >= 319 { return 1 }\nreturn 0"},
    "ford": {"link": "return x % 64"},
}
