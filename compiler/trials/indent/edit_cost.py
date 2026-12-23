"""Retrospective encoding prices, never generated agent traces."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
from statistics import median
import subprocess as sp
import sys
import tempfile

import tiktoken

from check import HERE, TERMINAL
import edit
import judge
import play
import tasks

RULE = (
    "Верни одну или несколько замен. Заголовок @L,D,N на отдельной строке, "
    "затем N новых строк. С L-й строки исходника удали D строк и вставь новые. "
    "Строки от 1, замены по возрастанию без пересечений."
)
OLD = "Верни целиком функцию с той же сигнатурой без пояснений и Markdown."


def evaluate(task, body, compilers):
    with tempfile.TemporaryDirectory() as work:
        path = Path(work)
        assert not play.nova(body, path)
        code = (path / "answer.c").read_bytes()
        for cli in compilers:
            result = sp.check_output(
                [
                    sys.executable,
                    "-S",
                    cli,
                    "--library",
                    "--emit-c",
                    path / "answer.nova",
                ],
                timeout=20,
            )
            assert result == code
        judge.build(task, path)
        raw = sp.check_output(["./run"], cwd=path, timeout=10)
        assert raw[::2] == raw[1::2] == judge.expected(task)
        return sha256(code).hexdigest()


def rows(compilers, run):
    edit.controls()
    enc = tiktoken.get_encoding("o200k_base")

    def cost(s):
        return len(enc.encode_ordinary(s))

    logs = json.loads((HERE / "sessions.json").read_text())
    with (HERE / "scores.csv").open() as f:
        scores = {r["seat"]: r for r in csv.DictReader(f)}
    assert len(logs) == len(scores) == 24
    for seat, (rep, task, style) in tasks.seats().items():
        shown, sent = logs[seat]
        score = scores[seat]
        source = tasks.layout(tasks.FUNCTIONS[task], style)
        card = shown["report"]
        assert card == tasks.screen(seat) and card.endswith(source) and OLD in card
        payload = sent["body"]
        prompt = tasks.PROMPT.format(terminal=TERMINAL).replace("NN", seat)
        command = f"python3 -S {TERMINAL} {seat} "
        base_in = cost(prompt) + cost(card) + cost(sent["report"])
        base_out = cost(command + "show\n") + cost(command + "send\n" + payload)
        assert (base_in, base_out) == (int(score["input"]), int(score["output"]))
        new_prompt = prompt.replace("полную функцию", "замены").replace(
            "исправленную функцию", "исправленные замены"
        )
        instructions = card.removesuffix(source).replace(
            OLD, RULE + " Сохрани сигнатуру, без пояснений и Markdown."
        )
        for target in ("exact", "styled"):
            body = payload if target == "exact" else tasks.layout(payload, style)
            a, b = play.Parser(body).items, play.Parser(payload).items
            assert [x[0] for x in a] == [x[0] for x in b]
            moved = sum(x != y for x, y in zip(a, b, strict=True))
            if run:
                digest = evaluate(task, body, compilers)
                print(
                    "compiled",
                    seat,
                    target,
                    digest,
                    int(digest == score["sha"]),
                    flush=True,
                )
                if target == "exact":
                    assert digest == score["sha"]
            prices = []
            for mode in ("span", "multi"):
                message, count = edit.encode(source, body, mode == "span")
                assert edit.apply(source, source, message) == body
                price = cost(command + "show\n") + cost(command + "send\n" + message)
                prices.append((mode, count, price))
            prices.append(("min", *min(prices, key=lambda r: r[2])[1:]))
            for numbered in (0, 1):
                display = source
                if numbered:
                    display = "".join(
                        f"{n} {line}"
                        for n, line in enumerate(source.splitlines(True), 1)
                    )
                incoming = (
                    cost(new_prompt)
                    + cost(instructions + display)
                    + cost(sent["report"])
                )
                for mode, count, out in prices:
                    yield dict(
                        seat=seat,
                        rep=rep,
                        task=task,
                        style=style,
                        target=target,
                        numbered=numbered,
                        mode=mode,
                        spans=count,
                        baseline_in=base_in,
                        baseline_out=base_out,
                        input=incoming,
                        output=out,
                        total=incoming + out,
                        positions=moved,
                        text_sha=sha256(body.encode()).hexdigest(),
                    )


def report(data):
    for target in ("exact", "styled"):
        for numbered in (1, 0):
            for mode in ("span", "multi", "min"):
                subset = [
                    r
                    for r in data
                    if (r["target"], r["numbered"], r["mode"])
                    == (target, numbered, mode)
                ]
                groups = (
                    ["all", *"ABCD", "four", "one", "zero"]
                    if mode == "multi"
                    else ["all"]
                )
                for group in groups:
                    part = [
                        x for x in subset if group in ("all", x["task"], x["style"])
                    ]
                    base = [r["baseline_in"] + r["baseline_out"] for r in part]
                    totals = [r["total"] for r in part]
                    rates = [
                        100 * (1 - n / d) for n, d in zip(totals, base, strict=True)
                    ]
                    print(
                        target,
                        numbered,
                        mode,
                        group,
                        len(part),
                        sum(base),
                        sum(totals),
                        round(median(rates), 3),
                        sum(x > 0 for x in rates),
                        sum(x["input"] for x in part),
                        sum(x["output"] for x in part),
                        sum(x["positions"] > 0 for x in part),
                    )


def sensitivity(data):
    """Same styled answer on both sides, an extra control after the main run."""
    enc = tiktoken.get_encoding("o200k_base")
    logs = json.loads((HERE / "sessions.json").read_text())
    for group in ("all", *"ABCD", "four", "one", "zero"):
        full, edits = [], []
        for r in data:
            if (r["target"], r["mode"], r["numbered"]) != ("styled", "multi", 0):
                continue
            if group not in ("all", r["task"], r["style"]):
                continue
            seat = r["seat"]
            body = tasks.layout(logs[seat][-1]["body"], r["style"])
            assert sha256(body.encode()).hexdigest() == r["text_sha"]
            cmd = f"python3 -S {TERMINAL} {seat} "
            show = len(enc.encode_ordinary(cmd + "show\n"))
            send = len(enc.encode_ordinary(cmd + "send\n" + body))
            full.append(r["baseline_in"] + show + send)
            edits.append(r["total"])
        rates = [100 * (1 - n / d) for n, d in zip(edits, full, strict=True)]
        print(
            "same-style",
            group,
            len(full),
            sum(full),
            sum(edits),
            round(median(rates), 3),
            sum(x > 0 for x in rates),
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--compiler", type=Path, action="append", default=[])
    opt.add_argument("--run", action="store_true")
    opt.add_argument("--new", type=Path)
    args = opt.parse_args()
    if args.compiler and not args.run:
        opt.error("compiler requires --run")
    data = list(rows(args.compiler, args.run))
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(data[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(data)
    if args.new:
        with args.new.open("x") as f:
            f.write(buf.getvalue())
    else:
        assert (HERE / "edits.csv").read_text() == buf.getvalue()
    report(data)
    sensitivity(data)
