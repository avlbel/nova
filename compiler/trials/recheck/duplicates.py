"""Fixed-command replay. Only remove bodies carried by the original card."""
import argparse
import csv
from io import StringIO
import json
from pathlib import Path
import re

import tiktoken

from author import answer
import cases
import edit_cases
from play import replay, response


def count_rows():
    encoder = tiktoken.get_encoding("o200k_base")
    def count(s):
        return len(encoder.encode_ordinary(s))
    for study in ("related", "edit"):
        edit = study == "edit"
        base = cases.ROOT / study
        with (base / "scores.csv").open() as f:
            scores = list(csv.DictReader(f))
        for row in scores:
            if row["related"] != "1":
                continue
            seat, task, pair = row["seat"], row["task"], int(row["pair"])
            log = [json.loads(s) for s in (base / "sessions" / (seat+".jsonl")).read_text().splitlines()]
            replay(seat, log, wide=not edit, answer=answer if edit else response)
            group = [r for r in log if r["task"] == task]
            old, new = edit_cases.case(pair,task)[:2] if edit else cases.case(pair,task,True)[:2]
            card = group[0]["output"]
            shown = set(re.findall(r"^(?:общий текст|было) fn (\w+)\(", card, re.M))
            assert len(shown) == int(row["included"])
            for name in shown:
                assert all(cases.source({name: m[name]}).strip() in card for m in (old, new))
            size = sum(count(r["command"]) + count(r["output"]) for r in group)
            assert size == int(row["total"])
            plain = marked = size
            repeats = commands = entirely = 0
            for i, r in enumerate(log):
                if r["task"] != task or not r["command"].startswith("show "):
                    continue
                names = r["command"].split()[1:]
                skip = [k for k in names if k in shown]
                if not skip:
                    continue
                keep = [k for k in names if k not in shown]
                commands += 1
                repeats += len(skip)
                entirely += not keep
                text = ""
                if keep:
                    ask = answer if edit else response
                    _, text = ask(seat, log[:i], ["show"]+keep, not edit)
                notice = "в карточке " + " ".join(skip)
                plain += count(text) - count(r["output"])
                marked += count(notice + ("\n"+text if text else "")) - count(r["output"])
            yield dict(study=study, seat=seat, task=task, pair=pair, included=len(shown),
                       repeated=repeats, affected=commands, entirely=entirely,
                       original=size, drop=plain, marked=marked)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    rows = list(count_rows())
    out = StringIO()
    writer = csv.DictWriter(out, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    if args.new:
        with args.new.open("x") as f:
            f.write(out.getvalue())
    else:
        assert out.getvalue() == (cases.ROOT / "duplicates.csv").read_text()
    for study in ("related", "edit"):
        totals = {k: sum(row[k] for row in rows if row["study"] == study)
                  for k in ("included", "repeated", "affected", "entirely", "original", "drop", "marked")}
        print(study, totals)
