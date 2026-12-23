"""Reproduce the observed transcripts and assess every submission."""

import csv
import json
from pathlib import Path
import tiktoken

import judge
import play
from tasks import PROMPT, seats, FUNCTIONS, layout

HERE = Path(__file__).parent
TERMINAL = "/temporary/jobs/sample/folder.py"


def verify():
    enc = tiktoken.get_encoding("o200k_base")

    def cost(s):
        return len(enc.encode_ordinary(s))

    assert cost(TERMINAL) == 7
    rows = json.loads((HERE / "sessions.json").read_text())
    assert list(rows) == list(seats())
    old = {task: judge.evaluate(task, s)[2] for task, s in FUNCTIONS.items()}
    for k, (rep, task, style) in seats().items():
        records = rows[k]
        prompt = PROMPT.format(terminal=TERMINAL).replace("NN", k)
        assert cost(prompt) == 129
        entered = cost(prompt)
        sent = 0
        allowed = True
        for i, r in enumerate(records):
            assert allowed and r["command"] == ("send" if i else "show")
            body = r["body"]
            reply, allowed = play.respond(k, i, body)
            assert reply == r["report"] and allowed == r["more"]
            entered += cost(reply)
            sent += cost(f"python3 -S {TERMINAL} {k} " + r["command"] + "\n" + body)
            if not i:
                continue
            status, sha, got = judge.evaluate(task, body)
            bad = regress = -1
            if got:
                bad = regress = 0
                for a, b, c in zip(old[task], judge.expected(task), got, strict=True):
                    if b != c:
                        bad += 1
                        regress += int(a == b)
            first = next(line for line in body.splitlines()[1:] if line.strip())
            yield dict(
                seat=k,
                rep=rep,
                task=task,
                style=style,
                attempt=i,
                final=int(not allowed),
                commands=i + 1,
                source_in=cost(layout(FUNCTIONS[task], style)),
                card=cost(records[0]["report"]),
                input=entered,
                source_out=cost(body),
                output=sent,
                spaces=len(first) - len(first.lstrip(" ")),
                status=status,
                wrong=bad,
                regress=regress,
                seconds=round((r["end"] - records[0]["start"]) / 1e9, 4),
                prep_us=round((records[0]["end"] - records[0]["start"]) / 1e3, 1),
                check_ms=round((r["end"] - r["start"]) / 1e6, 2),
                sha=sha,
            )
        assert not allowed


def render():
    import io

    buf = io.StringIO()
    table = list(verify())
    w = csv.DictWriter(buf, fieldnames=list(table[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(table)
    return buf.getvalue()


if __name__ == "__main__":
    print(render(), end="")
