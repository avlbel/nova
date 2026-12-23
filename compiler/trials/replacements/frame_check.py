"""Replay actual first transmissions and exhaustively cut candidate messages."""

from argparse import ArgumentParser
from collections import Counter
import json
import random
import re
import tiktoken

import assess
import desk
import frame
import judge
import results


def reject(s, msg, current=None):
    try:
        frame.apply(s, s if current is None else current, msg)
    except ValueError:
        return
    raise AssertionError((s, msg, current))


def verify(s, msg, expected, stats):
    assert frame.apply(s, s, msg) == expected
    reject(s, msg, s + "x\n")
    for j in range(len(msg)):
        reject(s, msg[:j])
    stats["valid"] += 1
    stats["stale"] += 1
    stats["cuts"] += len(msg)


def controls():
    desk.edit.controls()
    s = "x\ny\nz\n"
    msg = "@1,1\na\n@3,1\n@4,0\nb\n@end\n"
    stats = Counter()
    verify(s, msg, "a\ny\nb\n", stats)
    verify("", "@1,0\n\nx\n@end\n", "\nx\n", stats)
    verify(s, "@1,3\n@end\n", "", stats)
    for bad in [
        msg + "@end\n",
        msg + "a\n",
        msg.replace("a", "@end"),
        msg.replace("a", "@x"),
        msg.replace("a", "a\r"),
        msg.replace("a", "a\u2028"),
        msg.replace("@3", "@1"),
        msg.replace("@4", "@3"),
        msg.replace("@1", "@0"),
        msg.replace("@1", "@01"),
        msg.replace("@4", "@5"),
        "@end\n",
        "@2,0\n@end\n",
        "@1,2\n@2,0\nx\n@end\n",
        "@1,1,1\nx\n@end\n",
    ]:
        reject(s, bad)
    for bad in ("x", "x\r\n", "x\u0085\n", "\n\x0b\n"):
        reject(bad, "@1,1\n@end\n")
    # Interior erasure with an intact trailer is ambiguous. Keep the witness.
    assert frame.apply(s, s, msg.replace("a\n", "")) == "y\nb\n"
    print("controls", dict(stats))


def random_edits(n):
    rng = random.Random(231225)
    stats = Counter()
    for _ in range(n):
        old = [f"s{i}\n" for i in range(rng.randrange(24))]
        start = rng.randint(0, len(old))
        before = 0
        out = []
        msg = []
        while start <= len(old):
            remove = rng.randint(0, len(old) - start)
            inserted = [
                rng.choice(["v\n", "\n", "  x\n", "э\n", "x@y\n"])
                for _ in range(rng.randint(int(not remove), 4))
            ]
            out.extend(old[before:start])
            out.extend(inserted)
            msg.extend([f"@{start + 1},{remove}\n", *inserted])
            before = start + remove
            start = max(start + 1, before) + rng.randrange(4)
        verify(
            "".join(old), "".join(msg) + "@end\n", "".join(out + old[before:]), stats
        )
    print("generated", dict(stats))


def convert(body):
    # Look only at the two original coordinates. Never infer L or D by diff.
    return (
        re.sub(r"^@([0-9]+,[0-9]+),[0-9]+$", "@" + r"\1", body, flags=re.M) + "@end\n"
    )


def replay():
    logs = json.loads((desk.HERE / "sessions.json").read_text())
    first = {r["seat"]: r for r in results.rows() if r["attempt"] == "1"}
    last = {r["seat"]: r for r in results.rows() if r["final"] == "1"}
    enc = tiktoken.get_encoding("o200k_base")

    def cost(s):
        return len(enc.encode_ordinary(s))

    stats = Counter()
    groups = {style: Counter() for style in results.STYLES[1:]}
    for seat, (rep, task, style) in desk.seats().items():
        if style == "full":
            continue
        log = logs[seat]
        s = desk.tasks.FUNCTIONS[task]
        msg = convert(log[1]["body"])
        fixed = log[-1]["body"]
        assert frame.counted(msg) == fixed
        assert msg.isascii()
        source = desk.restore(task, style, fixed)
        verify(s, msg, source, stats)
        state, sha, got = judge.evaluate(task, source)
        assert (
            state == "ran" and got == judge.expected(task) and sha == last[seat]["sha"]
        )
        assert desk.respond(seat, 1, fixed) == (log[-1]["report"], False)
        card = log[0]["report"]
        assert card.count(desk.RULE) == 1
        new = card.replace(desk.RULE, frame.RULE)
        command = f"python3 -S {assess.TERMINAL} {seat} "
        base = (
            cost(desk.PROMPT.format(terminal=assess.TERMINAL).replace("NN", seat))
            + cost(command + "show\n")
            + cost(log[-1]["report"])
        )
        ideal = base + cost(card) + cost(command + "send\n" + fixed)
        sent = cost(command + "send\n" + msg)
        total = base + cost(new) + sent
        observed = int(last[seat]["input"]) + int(last[seat]["output"])
        assert ideal == observed or first[seat]["status"] == "format"
        groups[style].update(
            n=1,
            actual=observed,
            perfect=ideal,
            candidate=total,
            card_delta=cost(new) - cost(card),
            send_delta=sent - cost(command + "send\n" + fixed),
        )
        print(seat, task, style, observed, ideal, total)
    print("observed messages", dict(stats))
    for k, data in groups.items():
        print(k, dict(data))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=20000)
    args = opt.parse_args()
    controls()
    random_edits(args.random)
    replay()
