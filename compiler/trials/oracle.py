"""Opened after all submissions. Independent finite oracle for four Nova changes."""
import random

MAX = (1 << 64) - 1


def expected(task, x):
    if task == "sensor":
        v = x & 255
        band = sum(v >= b for b in (40, 128, 192))
        return {"live": band+1, "archive": 10+(v >> 6), "screen": 2*(band+1)}
    if task == "boxes":
        full, extra = divmod(x, 12)
        packages = full + bool(extra)
        return {"boxes": packages, "reserve": 3*packages, "docket": full % 7}
    if task == "clock":
        day = x % 1440
        hour, minute = divmod((day + 90) % 1440, 60)
        return {"display": hour*100 + minute, "alarm": hour, "backup": (day//60)*100 + day%60}
    if task == "tag":
        v = x & 15
        return {"publish": 0 if v == 0 else (16-v), "cache": (x >> 4) & 15}
    raise ValueError(task)


def inputs(task):
    # Exclude every input offered by the public packet or the fixed contract.
    public = {
        "sensor": {0, 39, 40, 64, 128, 192, 44, 49, 256},
        "boxes": {0, 1, 12, 13, 24, 25, 37, 46, 60},
        "clock": {0, 30, 60, 1350, 1439, 59, 1380, 1440, 70},
        "tag": {0, 1, 7, 15, 16, 20, 33, 99, 255},
    }[task]
    rng = random.Random(631973)
    probes = list(range(2890)) + [MAX-i for i in range(90)]
    probes.extend(rng.getrandbits(64) for _ in range(256))
    return list(dict.fromkeys(x for x in probes if x not in public))


def reference():
    return {
        "sensor": {"live": "let v = x % 256\nif v >= 40 && v < 64 { return 2 }\nreturn band(x) + 1"},
        "boxes": {"units": "if x % 12 == 0 { return x / 12 }\nreturn x / 12 + 1",
                  "docket": "return (x / 12) % 7"},
        "clock": {"display": "let v = (x % 1440 + 90) % 1440\nreturn (v / 60) * 100 + v % 60",
                  "alarm": "return display(x) / 100",
                  "backup": "let v = x % 1440\nreturn (v / 60) * 100 + v % 60"},
        "tag": {"publish": "let v = x % 16\nif v == 0 { return 0 }\nreturn 16 - v"},
    }
