"""A price edit shared by two consumers, requiring one new function body."""
import json
from random import Random

from cases import ROOT, ENTRIES, MORE, WORDS, key, source

BASE = ROOT / "edit"
SEED = 201698


def schedule():
    rng = Random(SEED)
    rows = [dict(pair=i, order="AB" if i % 2 == 0 else "BA", related=enabled)
            for i in range(6) for enabled in (False, True)]
    rng.shuffle(rows)
    return {f"s{i:02d}": row for i, row in enumerate(rows)}


def case(pair, task):
    rng = Random(SEED + pair * 100 + ord(task))
    labels = rng.sample(WORDS + MORE, 28)
    shared, wrappers, sides = labels[0], labels[1:5], labels[5:7]
    public = rng.sample(ENTRIES, 4)
    trigger = rng.randint(8, 29)
    standard = rng.randint(32, 46)
    factor = rng.randint(7, 11)
    extras = rng.sample(range(3, 10), 4)
    saved = rng.randint(4, 8)
    order = labels.copy()
    rng.shuffle(order)

    def bodies(discount):
        result = {k: f"return x % {i+4} + {i+2}" for i, k in enumerate(labels[7:])}
        result[shared] = (f"if x == {trigger} {{ return {standard-discount} }}\n"
                          f"return {standard} + x % {factor}")
        for i, name in enumerate(sides):
            result[name] = f"return {standard+i+1} + x % {factor+i+1}"
        for i, (entry, wrapper) in enumerate(zip(public, wrappers)):
            core = shared if i < 2 else sides[i-2]
            result[wrapper] = f"return {core}(x) + {i+1}"
            result[entry] = f"return {wrapper}(x) + {extras[i]}"
        return {k: result[k] for k in order + list(ENTRIES)}

    def oracle(x, stage):
        expected = {}
        for i, name in enumerate(public):
            bump = max(i - 1, 0)
            value = standard + bump + x % (factor+bump)
            if x == trigger and i < 2:
                off = 1
                if stage == "after":
                    off = saved - int(task == "A")
                elif stage == "goal" and (task == "A" or i == 0):
                    off = saved
                value = standard - off
            expected[name] = value + i + 1 + extras[i]
        return expected

    jobs = []
    for name in ENTRIES:
        item = dict(entry=name, lo=0, hi=31)
        first = oracle(trigger, "before")[name]
        goal = oracle(trigger, "goal")[name]
        if first != goal:
            item["change"] = [trigger, first, goal]
        jobs.append(item)
    old, new, solution = bodies(1), bodies(saved - int(task == "A")), bodies(saved)
    if task == "B":
        name = public[1]
        previous = oracle(trigger, "before")[name]
        solution[name] = f"if x == {trigger} {{ return {previous} }}\n" + new[name]
    return old, new, dict(checks=jobs), oracle, solution


def manifest():
    rows = []
    for pair in range(6):
        for task in "AB":
            old, new, request, oracle, answer = case(pair, task)
            rows.append(dict(pair=pair, task=task, before=key(source(old)), after=key(source(new)),
                             request=key(json.dumps(request)), solution=key(source(answer)),
                             goal=key(json.dumps([oracle(x, "goal") for x in range(2048)]))))
    return dict(schedule=schedule(), fixtures=rows)
