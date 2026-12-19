"""Replay the trusted examples through the two CLI formats, or read saved counts."""
import argparse
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from impact.batch.review import MAX
from impact.batch.study import HERE, bundle, read, write
from impact.witness.examples import texts
from trials.tasks import render

TABLE = HERE/"tokens.csv"
SAMPLE = HERE/"brief.txt"
LABEL = {"выполнено": "matches-on-domain", "нарушено": "violation", "неизвестно": "unknown"}


def cases():
    raw, spec = bundle()
    yield "requested", raw, spec, True, 1
    yield "refusal", raw, spec, False, 2
    yield "narrow", *bundle(narrow=True), True, 1
    yield "invalid", raw, {"target": "core", "checks": []}, True, 2
    for name in ("double", "late"):
        row = dict(entry="output", lo=0, hi=2047)
        if name == "double":
            row["change"] = [463, 17, 18]
        yield name, [s.encode() for s in texts(name)], dict(target="core", checks=[row]), True, 1
    names = [f"consumer_{i}" for i in range(32)]
    bodies = dict.fromkeys(names, "return core(x)")
    raw = [render(dict(core=f"return {n}", **bodies)).encode() for n in (MAX-1, MAX)]
    checks = [dict(entry=name, lo=MAX, hi=MAX) for name in names]
    yield "long", raw, dict(target="core", checks=checks), True, 1


def decode(token):
    if token.isdecimal():
        return token
    reason, site = token.split("@")
    return dict(trap=reason, site=site)


def check_observation(string, obs):
    x, pair = string.split("=")
    a, b = pair.split("→")
    assert obs == dict(x=x, before=decode(a), after=decode(b))


def validate(output, result):
    header, *lines = output.splitlines()
    target, count, label, *error = header.split()
    assert target == result.get("target", "?") and LABEL[label] == result["status"]
    assert int(count) == len(lines) == len(result.get("checks", []))
    assert " ".join(error) == result.get("reason", "")
    for line, row in zip(lines, result.get("checks", []), strict=True):
        name, bounds, label, rest = line.split(" ", 3)
        assert (name, bounds.split("..")) == (row["entry"], [row["lo"], row["hi"]])
        assert LABEL[label] == row["status"]
        if "change" in row:
            key, triple, rest = rest.split(" ", 2)
            assert key == "требуется" and re.split("[=→]", triple) == row["change"]
        if label == "неизвестно":
            assert rest == row["reason"]
            continue
        if "change" in row:
            answer, rest = rest.split(" ", 1)
            assert answer == ("да" if row["required"] else "нет")
            if answer == "нет":
                key, actual, rest = rest.split(" ", 2)
                assert key == "получено"
                check_observation(actual, row["observed"])
        key, number, *witness = rest.split(" ", 2)
        assert key == "прочих" and int(number) == row["other_count"]
        if int(number):
            assert witness[0].startswith("пример ")
            check_observation(witness[0][7:], row["examples"][0])
        else:
            assert not witness


def measure(folder):
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")

    def tokens(s):
        return len(enc.encode(s))

    for name, pair, spec, chains, expected in cases():
        a, b, q = (folder/s for s in ("a.nova", "b.nova", "request.json"))
        for path, data in zip((a, b), pair, strict=True):
            path.write_bytes(data)
        q.write_text(json.dumps(spec, separators=(",", ":"))+"\n")

        def command(*flags):
            args = [sys.executable, HERE/"review.py", a, b, q, "--run", "--reuse", *flags]
            p = sp.run(args+(["--chains"] if chains else []), text=True, capture_output=True, timeout=60)
            assert p.returncode == expected and not p.stderr, (name, p)
            return p.stdout

        full, brief = command(), command("--brief")
        result = json.loads(full)
        validate(brief, result)
        if name in ("requested", "narrow"):
            rows = [r for r in read(HERE/"checks.csv") if r["scope"] == name]
            for row, check in zip(rows, result["checks"], strict=True):
                assert row["entry"] == check["entry"] and row["status"] == check["status"]
                assert int(row["failures"]) == check["other_count"]+int(not check.get("required", True))
        yield dict(case=name, exit=expected, request=tokens(q.read_text()),
                   json=tokens(full), brief=tokens(brief)), brief


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--run", type=Path)
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    if args.run or args.verify:
        with tempfile.TemporaryDirectory() as tmp:
            rows, responses = zip(*measure(Path(tmp)))
        if args.run:
            args.run.mkdir()
            write(args.run/TABLE.name, rows)
            (args.run/SAMPLE.name).write_text(responses[0])
        else:
            assert responses[0] == SAMPLE.read_text()
            assert read(TABLE) == [{k: str(v) for k, v in r.items()} for r in rows]
    print((args.run/TABLE.name if args.run else TABLE).read_text(), end="")
