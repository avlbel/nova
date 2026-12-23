"""D134. Compare exact CLI responses, cost and retained operand coordinates."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import platform
import re
import subprocess as sp
from tempfile import TemporaryDirectory

from digit_cli import Commands as Prior
import select_cli as old

SEEDS = (22341, 22342)


class Commands(old.Commands):
    base = "d937333bce5ebb0cde74155945f71e9646b8674e"
    new = "37a248272c09a9127fa626d7c803fd797e3dea65"
    cases = dict(
        Prior.cases,
        second=Prior.cases["direct"].replace("row.stock / 1048576", "row.stock / 4"),
    )
    pairs = (("plain", "plain"), ("base", "plain"))

    def options(self, mode):
        return ["--ir-digits"] if mode in ("plain", "base") else []

    def __init__(self, tmp):
        super().__init__(tmp)
        self.roots.pop(self.feature)
        self.roots["other"] = self.roots["base"]
        self.roots["control"] = self.roots["plain"]


def corpus(cli):
    totals = Counter()
    for name, library, src in old.corpus(True, Prior.new):
        for enabled in (False, True):
            left, right = ("base", "plain") if enabled else ("other", "control")
            for inspect in (False, True):
                a = cli.invoke(src, left, library, inspect)[0]
                b = cli.invoke(src, right, library, inspect)[0]
                assert a == b, (name, library, enabled, inspect)
                if a[0]:
                    x = cli.invoke(src, left, library, inspect, False)[0]
                    y = cli.invoke(src, right, library, inspect, False)[0]
                    assert x == y and x[0] == 1
                elif enabled and inspect:
                    applied = any(
                        row["ir"]["digits"]["applied"]
                        for row in json.loads(a[1]).values()
                    )
        totals["error" if a[0] else "changed" if applied else "same"] += 1
    print(dict(totals))
    assert sum(totals.values()) == 242 and totals["changed"] == 2


def edit(text, radix, changes, first):
    """Derive coordinates directly from source, independent of the IR matcher."""
    pieces = re.split(rf"\b{radix}\b", text)
    out = pieces[0]
    target = []
    for i, tail in enumerate(pieces[1:]):
        word = changes.get(i, str(radix))
        inner = word.lstrip("(\n \t")
        prefix = out + word[: len(word) - len(inner)]
        site = f"{prefix.count(chr(10)) + 1}:{len(prefix) - prefix.rfind(chr(10))}"
        if first <= i < first + 4:
            target.append([site, int(word) if word.isdigit() else None])
        out += word + tail
    assert len(target) == 4 and max(changes) < len(pieces) - 1
    return out, target


def operands(cli):
    import tiktoken

    enc = tiktoken.get_encoding("o200k_base")
    print(
        "versions",
        tiktoken.__version__,
        enc.name,
        sp.check_output(["jq", "--version"], text=True).strip(),
    )

    def cost(blob, key):
        p = sp.run(
            ["jq", "-ce", "." + key + ".ir.digits"],
            input=blob,
            capture_output=True,
            check=True,
        )
        assert not p.stderr
        return len(enc.encode_ordinary(p.stdout.decode()))

    distinct = set()
    extra = []
    for name, r in (("direct", 1048576), ("close", 2097152)):
        src = cli.cases[name]
        cases = [
            ("single", {i: str(r - 1)}, i // 4 * 4) for i in range(src.count(str(r)))
        ]
        cases += [
            ("two", {0: "16", 2: "4"}, 0),
            ("expr", {0: "(\n   16 + 0\n )"}, 0),
            ("spelling", {1: "0" + str(r)}, 0),
            ("negative", {2: "(-1)"}, 0),
            ("rename", {3: "row.stock"}, 0),
            ("zero", {1: "0"}, 0),
        ]
        if name == "direct":
            cases.extend(
                [("groups", {2: "16", 4: "4"}, 0), ("expr2", {5: "( 16 + 0 )"}, 4)]
            )
        for label, values, first in cases:
            modified = (
                src.replace("work", "fold").replace("stock", "size")
                if label == "rename"
                else src
            )
            key = "fold" if label == "rename" else "work"
            text, expected = edit(modified, r, values, first)
            if label == "rename":
                text = text.replace("row.stock", "row.size")

            def reply(mode, inspect=True):
                (rc, out, err), _ = cli.invoke(text, mode, inspect=inspect)
                assert not rc and not err, (name, label, err)
                return out

            before, after = reply("base"), reply("plain")
            report = json.loads(after)
            reason = report[key]["ir"]["digits"]
            assert reason == dict(
                applied=False, reason="same radix", operands=expected
            ), (name, label, reason, expected)
            reason.pop("operands")
            assert json.loads(before) == report
            assert reply("other") == reply("control")
            assert (
                reply("plain", False) == reply("base", False) == reply("control", False)
            )
            if label == "single":
                distinct.add(after)
                extra.append(cost(after, key) - cost(before, key))
            print(name, label, expected, cost(before, key), cost(after, key))
    for name, src in cli.cases.items():
        if name in ("mismatch", "second"):
            continue
        assert (
            cli.invoke(src, "base", inspect=True)[0]
            == cli.invoke(src, "plain", inspect=True)[0]
        )
    print("distinct", len(distinct), "cost", min(extra), max(extra))
    assert len(distinct) == len(extra) == 12 and 0 < min(extra) <= max(extra) <= 64


def run(cli, root, seed, verify):
    refs = {}
    outputs = []
    for name, text in cli.cases.items():
        for key in ("base", "plain"):
            reply, _ = cli.invoke(text, key, inspect=True)
            rc, out, err = refs[name, key] = reply
            assert rc == 0 and not err
            outputs.append(
                dict(
                    case=name,
                    mode=key,
                    source=old.runtime.digest(text.encode()),
                    output=old.runtime.digest(out),
                    size=len(out),
                )
            )
        assert (refs[name, "base"] != refs[name, "plain"]) == (
            name in ("mismatch", "second")
        )
    env = dict(
        base=cli.base,
        new=cli.new,
        cpu=0,
        python=platform.python_version(),
        os=platform.platform(),
        processor=old.runtime.environment(0)["model name"],
        seed=seed,
        rounds=old.ROUNDS,
    )
    if verify:
        assert json.loads((root / "env.json").read_text()) == env
        assert old.runtime.read(root / "outputs.csv") == [
            {k: str(v) for k, v in row.items()} for row in outputs
        ]
        return
    assert os.sched_getaffinity(0) == {0}
    root.mkdir()
    (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
    old.s.sc.write(root / "outputs.csv", outputs)
    rows = []
    for point in old.schedule(seed, cli.cases, cli.pairs):
        if not point["position"]:
            print("round", point["round"] + 1, flush=True)
        for side in "ba" if point["flip"] else "ab":
            name, key = point["case"], point[side]
            reply, point[side + "_ns"] = cli.invoke(cli.cases[name], key, inspect=True)
            assert reply == refs[name, key]
        rows.append(point)
    old.s.sc.write(root / "times.csv", rows)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    p = argparse.ArgumentParser()
    group = p.add_mutually_exclusive_group()
    group.add_argument("--corpus", action="store_true")
    group.add_argument("--tokens", action="store_true")
    group.add_argument("--new", type=Path)
    group.add_argument("--match", action="store_true")
    p.add_argument("--repeat", action="store_true")
    a = p.parse_args()
    seed = SEEDS[a.repeat]
    root = a.new or old.HERE / ("radix-repeat" if a.repeat else "radix")
    if a.corpus or a.tokens or a.new or a.match:
        with TemporaryDirectory() as work:
            cli = Commands(Path(work))
            if a.corpus:
                corpus(cli)
            elif a.tokens:
                operands(cli)
            else:
                run(cli, root, seed, a.match)
    if not (a.corpus or a.tokens):
        old.report(root, seed, Commands)
