"""One response to both tasks. Score against raw source lines, without a compiler."""
from hashlib import sha256
import json
from pathlib import Path

from cards import cards, seats, PROMPT, INFO
from reader import tokens


def load():
    here = Path(__file__).parent
    answers = json.loads((here/"answers.json").read_text())
    hashes = json.loads((here/"cards.json").read_text())
    inputs, expected = cards()
    assert answers.keys() == hashes.keys() == inputs.keys() == seats().keys()
    rows = []
    for name, (triple, order, mode) in seats().items():
        text = inputs[name]
        assert sha256(text.encode()).hexdigest() == hashes[name]
        raw = answers[name]
        response = json.loads(raw)
        assert response.keys() == expected.keys()
        scores = []
        for task, correct in expected.items():
            items = response[task]
            assert len(items) == len(correct) == 4 and all(isinstance(s, str) for s in items)
            scores.append(sum(a == b for a,b in zip(items, correct, strict=True)))
        prompt = PROMPT.replace("p00", name)
        command = prompt.split("`")[1]
        rows.append(dict(name=name, triple=triple, order=order, mode=mode,
                         files=scores.count(4), lines=sum(scores), card=tokens(text),
                         out=tokens(raw), overhead=tokens(prompt)+tokens(command)))
    return rows


def show(rows):
    costs = {}
    for mode in INFO:
        group = [r for r in rows if r["mode"] == mode]
        files, lines, card, out, shell = (sum(r[key] for r in group)
            for key in ("files", "lines", "card", "out", "overhead"))
        costs[mode] = (card+out)/files if files else None
        print(mode, "files", files, "lines", lines, "card", card, "out", out,
              "extra", shell, "unit", costs[mode], (card+out+shell)/files if files else None)
    if all(costs.values()):
        print("savings %", {k:round(100*(1-costs["blocks"]/v), 3) for k,v in costs.items()})


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    rows = load()
    show(rows)
    for i in range(4):
        print("omit", i)
        show([r for r in rows if r["triple"] != i])
