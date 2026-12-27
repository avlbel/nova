"""Small two-revision repair tasks. Programs and the hidden oracle are authored separately."""
from hashlib import sha256
import json
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parent
SEED = 201694
WORDS = "ash birch chalk dove ember fern glen hail iris jade kelp lake moss oak pine quartz reed sand tide wool".split()
MORE = """alder bear bird bluff braid brook brush cedar cliff cloud coral crane creek crow
daisy dawn deer dune eagle echo elm fin fox frost gale gate grass grove gull hazel hill
holly ivy lily linen maple mist moon nest night ocean pearl pike pond poppy rain ridge rock
rose shell shore sky snow sparrow star steel stone sun swan thorn trail trout tulip vine wave wind""".split()
ENTRIES = ("red", "blue", "gold", "grey")


def root(wide):
    return ROOT / "related" if wide else ROOT


def schedule(wide=False):
    rng = Random(SEED + wide)
    feature = "related" if wide else "paths"
    rows = []
    for pair in range(6):
        paths = [False, True]
        rng.shuffle(paths)
        for enabled in paths:
            rows.append({"pair": pair, feature: enabled, "order": "AB" if pair % 2 == 0 else "BA"})
    rng.shuffle(rows)
    return {f"s{i:02d}": row for i, row in enumerate(rows)}


def case(pair, kind, wide=False):
    rng = Random(SEED + wide + 100 * pair + ord(kind))
    labels = rng.sample(WORDS + MORE, 60) if wide else rng.sample(WORDS, 12)
    names = labels[:12]
    leaves, middle, high = names[:4], names[4:8], names[8:]
    old = [rng.randrange(2, 6) for _ in ENTRIES]
    new = [v + rng.randrange(1, 4) for v in old]
    triggers = rng.sample(range(8, 29), 4)
    bad, shared = rng.sample(range(4), 2)
    order = labels.copy()
    rng.shuffle(order)

    def bodies(values):
        rows = {name: f"return x % {i+2}" for i, name in enumerate(labels[12:])}
        for i, entry in enumerate(ENTRIES):
            leaf, inner, outer = leaves[i], middle[i], high[i]
            rows[leaf] = f"if x == {triggers[i]} {{ return {values[i]} }}\nreturn x % {i+3}"
            rows[inner] = f"return {leaf}(x)"
            rows[outer] = f"return {inner}(x)"
            extra = ""
            if kind == "B" and i == bad:
                extra = f" + {leaves[shared]}(x % 8)"
            rows[entry] = f"return {outer}(x){extra} + {i+1}"
        return {k: rows[k] for k in order + list(ENTRIES)}

    def expected(x, stage, revert=None):
        answers = {}
        for j, entry in enumerate(ENTRIES):
            value = x % (j + 3)
            if x == triggers[j]:
                changed = stage == "after" or (stage == "goal" and j != bad)
                value = new[j] if changed and leaves[j] != revert else old[j]
            if j == bad and kind == "B":
                value += (x & 7) % (shared + 3)
            answers[entry] = value + j + 1
        return answers

    jobs = []
    for j, name in enumerate(ENTRIES):
        item = dict(entry=name, lo=0, hi=31)
        if j != bad:
            x = triggers[j]
            item["change"] = [x, expected(x, "before")[name], expected(x, "goal")[name]]
        jobs.append(item)
    return bodies(old), bodies(new), dict(checks=jobs), expected


def source(bodies):
    return "".join(f"fn {name}(x:usize)->usize {{ {body} }}\n" for name, body in bodies.items())


def key(data):
    return sha256(data.encode()).hexdigest()


def manifest(wide=False):
    rows = []
    for pair in range(6):
        for kind in "AB":
            old, new, request, oracle = case(pair, kind, wide)
            rows.append(dict(pair=pair, task=kind, before=key(source(old)), after=key(source(new)),
                             request=key(json.dumps(request)),
                             goal=key(json.dumps([oracle(x, "goal") for x in range(2048)]))))
    return dict(schedule=schedule(wide), fixtures=rows)
