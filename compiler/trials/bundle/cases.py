"""Generate individual library texts and assign seats independently of repair answers."""
import hashlib
import json
from pathlib import Path
from random import Random
import time

ROOT = Path(__file__).resolve().parent
TASKS = "ER"
NAMES = "abcdefgh"
SEED = 201721
MAX = 2**64-1

RULES = {
    "E": ("prev < limit && cur >= limit", "prev >= limit && cur < limit",
          "prev <= limit && cur > limit", "prev > limit && cur <= limit",
          "prev != limit && cur == limit", "prev == limit && cur != limit",
          "prev < cur && cur >= limit", "prev > cur && cur <= limit"),
    "R": ("cur >= limit", "cur < limit", "cur > limit", "cur <= limit",
          "cur == limit", "cur != limit", "cur > 0 && cur < limit", "cur == 0 || cur >= limit"),
}

DESCRIPTIONS = {
    "E": ("снизу до порога или выше", "с порога или выше строго вниз за порог",
          "с порога или ниже строго вверх за порог", "сверху до порога или ниже",
          "переход на порог с другого значения", "переход с порога на другое значение",
          "любой рост до порога или выше", "любое уменьшение до порога или ниже"),
    "R": ("не меньше порога", "меньше порога", "больше порога", "не больше порога",
          "равно порогу", "отлично от порога", "положительно и ниже порога",
          "ноль либо не меньше порога"),
}

BOUND = "i < xs.len && i < dst.len"
BROKEN = {
    "E": {(2,"W"): "i < xs.len && i < out.len", (2,"U"): "x",
          (5,"P"): "prev == limit && cur > limit", (7,"Y"): "i > 0"},
    "R": {(0,"P"): "cur >= threshold", (2,"Y"): "cur >= limit", (4,"W"): "i < xs.len && i < out.len",
          (4,"N"): "zero", (5,"W"): "i < xs.len", (7,"P"): "x == 0 || cur >= limit"},
}

EDGE = """fn edge{index}(xs: &Array<usize>, dst: &mut Array<usize>, limit: usize) -> usize {{
    var i: usize = 0
    var prev: usize = 0
    while {W} {{
        let cur = xs[i]
        if i > 0 && {P} {{
            dst[i] = {Y}
        }} else {{
            dst[i] = {N}
        }}
        prev = {U}
        i = i + 1
    }}
    return i
}}
"""
RUN = """fn run{index}(xs: &Array<usize>, dst: &mut Array<usize>, limit: usize) -> usize {{
    var i: usize = 0
    var count: usize = 0
    while {W} {{
        let cur = xs[i]
        if {P} {{
            count = {Y}
        }} else {{
            count = {N}
        }}
        dst[i] = count
        i = i + 1
    }}
    return i
}}
"""


def digest(value):
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def stamp(data):
    return digest(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",",":")))


def save(path, data):
    with path.open("x") as f:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=f)


def manifest(kit):
    data = (kit/"SHA256SUMS").read_bytes()
    names = set()
    for line in data.decode().splitlines():
        checksum, name = line.split("  ")
        assert name in {"check", "emit", "check-series", "prefix.h", "c11.sh"} and name not in names
        assert digest((kit/name).read_bytes()) == checksum
        names.add(name)
    assert len(names) == 5
    return digest(data)


def checked_kit(kit):
    current = manifest(kit)
    assert current == json.loads((ROOT/"sealed.json").read_text())["kit"]
    return current


def assignments():
    rng = Random(SEED)
    seats = []
    for p in range(6):
        keys = {}
        for task in TASKS:
            failed = {i for i, _ in BROKEN[task] if i != 5}
            first = (0, (8-len(failed))//2, 8-len(failed))[p%3]
            rest = list(range(8))
            while True:
                rng.shuffle(rest)
                if next(k for k, i in enumerate(rest) if i in failed) == first:
                    break
            keys[task] = rest
        for enabled in (False, True):
            seats.append(dict(pair=p, order="RE" if p%2 else "ER", series=enabled, keys=keys))
    rng.shuffle(seats)
    return {f"s{i:02d}": seat for i, seat in enumerate(seats)}


def slots(task, i, broken=True):
    values = dict(W=BOUND, P=RULES[task][i], Y="i + 1" if task=="E" else "count + 1", N="0")
    if task == "E":
        values["U"] = "cur"
    if broken:
        for (index, key), v in BROKEN[task].items():
            if index == i:
                values[key] = v
    return values


def render(task, i, values):
    return (EDGE if task=="E" else RUN).format(index=i, **values)


def correct(task):
    return [render(task, i, slots(task, i, False)) for i in range(8)]


def draft(task):
    return [slots(task, i) for i in range(8)]


def expected(task, index, xs, n, limit):
    """Check R by the position of the last non-member, without a running count."""
    ys = []
    last = -1
    k = limit
    for j, x in enumerate(xs[:n]):
        if task == "E":
            if j == 0:
                ys.append(0)
                continue
            p = xs[j-1]
            event = (p < k <= x, p >= k > x, p <= k < x, p > k >= x, p != x == k, k == p != x,
                     p < x and x >= k, p > x and x <= k)[index]
            ys.append(j+1 if event else 0)
        else:
            assert task == "R"
            if (x<k, x>=k, x<=k, x>k, x!=k, x==k, x==0 or x>=k, 0<x<k)[index]:
                last = j
            ys.append(j-last)
    return ys


def read_log(path):
    if not path.exists():
        return []
    return [json.loads(row) for row in path.read_text().splitlines()]


def event(path, task, args, handler):
    started = time.time_ns()
    rows = read_log(path)
    text = handler(rows)
    row = dict(task=task, args=args, text=text, start_ns=started, end_ns=time.time_ns())
    with path.open("a") as out:
        print(json.dumps(row, ensure_ascii=False), file=out)
    print(text)
