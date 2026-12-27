"""Reproduce reports and check each distinct repair on all four outputs."""
import argparse
import csv
import json
from pathlib import Path
import sys
import tempfile

from cases import ROOT, ENTRIES, case, key, manifest, root, schedule, source
from play import replay
sys.path.insert(0, str(ROOT.parents[1]))
from impact.batch.review import Cost, compile_one, observe
from impact.recheck.compact import render
from impact.recheck.review import evaluate


def observe_module(module):
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "probe"
        cost = Cost()
        compile_one(exe, source(module), ENTRIES, cost)
        return {name: observe(exe, i, range(2048), cost) for i, name in enumerate(ENTRIES)}


def checked_cases(wide):
    reports, verdicts = {}, {}
    for pair in range(6):
        for task in "AB":
            tag = str(pair) + task
            old, new, spec, oracle = case(pair, task, wide)
            raw = [source(m).encode() for m in (old, new)]
            code, result = evaluate(raw, spec, run=True)
            assert code == 1
            if wide:
                assert len(new) == 64
                _, context = evaluate(raw, spec, run=True, related=True)
                part = context.pop("related")
                assert not part["omitted"] and result == context
                reports[tag] = [render(result), render(dict(context, related=part))]
            else:
                reports[tag] = [render(result, paths=mode) for mode in (False, True)]
            expected = {name: [oracle(x, "goal")[name] for x in range(2048)] for name in ENTRIES}
            for stage, module in (("before", old), ("after", new)):
                obtained = observe_module(module)
                assert all(obtained[name][x] == oracle(x, stage)[name]
                           for x in range(2048) for name in ENTRIES)
            rejected = sorted(k for k in ENTRIES if obtained[k] != expected[k])
            assert len(rejected) == 1
            choices = {"skip": rejected}
            for k in old:
                values = observe_module({**new, k: old[k]}) if old[k] != new[k] else obtained
                choices[k] = sorted(name for name in ENTRIES if values[name] != expected[name])
            assert sum(not v for v in choices.values()) == 1
            verdicts[tag] = choices
    return reports, verdicts


def score(folder, verdicts, wide):
    feature = "related" if wide else "paths"
    import tiktoken
    tokenizer = tiktoken.get_encoding("o200k_base")
    def count(s):
        return len(tokenizer.encode_ordinary(s))
    rows = []
    for seat, setup in schedule(wide).items():
        log = [json.loads(line) for line in (folder / (seat+".jsonl")).read_text().splitlines()]
        replay(seat, log, wide)
        for task in setup["order"]:
            group = [r for r in log if r["task"] == task]
            assert group[0]["command"] == "card" and group[-1]["command"].startswith("fix ")
            fix = group[-1]["command"].split()[1]
            failed = verdicts[str(setup["pair"]) + task][fix]
            sent = sum(count(r["command"]) for r in group)
            received = sum(count(r["output"]) for r in group)
            details = {feature: int(setup[feature])}
            if wide:
                card = group[0]["output"]
                details["included"] = card.count("общий текст fn ") + card.count("было fn ")
            rows.append(dict(seat=seat, task=task, pair=setup["pair"], **details,
                             fix=fix, correct=int(not failed), failures=" ".join(failed),
                             commands=len(group), bodies=sum(len(r["command"].split())-1 for r in group[1:-1]),
                             card=count(group[0]["output"]), sent=sent, received=received,
                             total=sent+received, elapsed_ns=group[-1]["time_ns"]-group[0]["time_ns"]))
    for task in ("A", "B", "AB"):
        for enabled in (0, 1):
            subset = [row for row in rows if row["task"] in task and row[feature] == enabled]
            wins = sum(r["correct"] for r in subset)
            total = sum(r["total"] for r in subset)
            print(task, enabled, wins, len(subset), total, total / wins if wins else None)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--wide", action="store_true", help="study of related definitions")
    opts = parser.parse_args()
    base = root(opts.wide)
    if not __debug__ or sum((opts.prepare, opts.verify, opts.save)) > 1:
        parser.error("keep assertions, one mode")
    if opts.prepare or opts.verify:
        reports, verdicts = checked_cases(opts.wide)
        for name, data in (("reports", reports), ("verdicts", verdicts), ("sealed", manifest(opts.wide))):
            path = base / (name+".json")
            if opts.prepare:
                with path.open("x") as f:
                    print(json.dumps(data, indent=2, ensure_ascii=False), file=f)
            else:
                assert data == json.loads(path.read_text())
        print("12 pairs, four distinct changes each, unique solution")
    else:
        assert json.loads((base / "sealed.json").read_text()) == manifest(opts.wide)
        rows = score(base / "sessions", json.loads((base / "verdicts.json").read_text()), opts.wide)
        if opts.save:
            with (base / "scores.csv").open("x", newline="") as out:
                writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
        else:
            with (base / "scores.csv").open() as f:
                assert list(csv.DictReader(f)) == [{k: str(v) for k,v in row.items()} for row in rows]
