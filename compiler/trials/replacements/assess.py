"""Evaluate *every* attempted transmission. Counts are cumulative per seat."""

import csv
import io
import json
import sys
import tiktoken

from desk import HERE, PROMPT, display, respond, restore, seats, tasks
import judge

TERMINAL = "/temporary/path/to/sample/logs/run.py"


def verify():
    enc = tiktoken.get_encoding("o200k_base")

    def cost(s):
        return len(enc.encode_ordinary(s))

    assert cost(TERMINAL) == 9
    logs = json.loads((HERE / "sessions.json").read_text())
    assert list(logs) == list(seats())
    old = {k: judge.evaluate(k, s)[2] for k, s in tasks.FUNCTIONS.items()}
    for k, (rep, task, style) in seats().items():
        rows = logs[k]
        command = f"python3 -S {TERMINAL} {k} "
        entered = cost(PROMPT.format(terminal=TERMINAL).replace("NN", k))
        sent = 0
        more = True
        for i, row in enumerate(rows):
            assert more and row["command"] == ("send" if i else "show")
            body = row["body"]
            reply, more = respond(k, i, body)
            assert reply == row["report"] and more == row["more"]
            entered += cost(reply)
            sent += cost(command + row["command"] + "\n" + body)
            if not i:
                assert not body
                continue
            try:
                code = restore(task, style, body)
            except ValueError:
                status, sha, got = "format", "", b""
            else:
                status, sha, got = judge.evaluate(task, code)
            bad = regress = -1
            if got:
                bad = regress = 0
                for a, b, c in zip(old[task], judge.expected(task), got, strict=True):
                    if b != c:
                        bad += 1
                        regress += int(a == b)
            yield dict(
                seat=k,
                rep=rep,
                task=task,
                style=style,
                attempt=i,
                final=int(not more),
                commands=i + 1,
                source_in=cost(display(tasks.FUNCTIONS[task], style)),
                card=cost(rows[0]["report"]),
                input=entered,
                source_out=cost(body),
                output=sent,
                status=status,
                wrong=bad,
                regress=regress,
                seconds=round((row["end"] - rows[0]["start"]) / 1e9, 4),
                prep_us=round((rows[0]["end"] - rows[0]["start"]) / 1e3, 1),
                check_ms=round((row["end"] - row["start"]) / 1e6, 2),
                sha=sha,
            )
        assert not more


if __name__ == "__main__":
    if not __debug__:
        sys.exit("use Python without -O")
    table = list(verify())
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(table[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(table)
    print(buf.getvalue(), end="")
