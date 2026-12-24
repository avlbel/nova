"""Cross-check snapshot facts, bounds, first errors and use by the private host."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import chain, islice
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import bind_check as old
import bind_patch
import guard_cases as cases
import guard_check as guard
import guard_patch
import host
import snapshot_patch as patch
import snapshot_ref as ref
import verify as v


class Consumer:
    def __init__(self, root):
        self.root = root
        for mode in ("stock", "bound"):
            folder = root / mode
            host.build(folder, None)
            if mode == "bound":
                bind_patch.install(folder)
                guard_patch.consumer(folder)
                patch.consumer(folder)
            child = (v.HERE / "bind_child.py").read_text()
            mark = "    except Error as err:"
            child = patch.change(child, mark, """    except RuntimeError as err:
        if str(err) != "inconsistent snapshot type":
            raise
        return ["inconsistent"]
""" + mark)
            (folder / "child.py").write_text(child)

    def reply(self, mode, rows):
        data = b"".join(json.dumps(r).encode() + b"\n" for r in rows)
        p = sp.run([sys.executable, "-S", "child.py", mode], input=data,
                   cwd=self.root / mode, env=dict(os.environ, PYTHONHASHSEED="0"),
                   capture_output=True, timeout=100)
        assert not p.returncode and not p.stderr, (mode, p.stderr[-700:])
        values = [json.loads(row) for row in p.stdout.splitlines()]
        assert len(values) == len(rows) and all(len(r) == 2 for r in values)
        return values

    def controls(self):
        rows = []
        docs = list(ref.directed())
        for i, erase in ((0, True), (0, False), (16, False)):
            p = ref.Reference(docs[i])
            links = p.targets.copy()
            at = next(iter(p.sites))
            assert links[at] == p.entities["Job"]
            links[at] = 0 if erase else p.entities["Task"]
            rows.append((docs[i], links))
        stock, bound = (self.reply(mode, rows) for mode in ("stock", "bound"))
        assert bound[0] == stock[0] and all(x[0] == "ok" for x in bound[0])
        assert all(x[0] == "inconsistent" for x in bound[1])
        assert bound[2] == stock[2] and all(x[0] == "E_MOVE" for x in bound[2])
        print("controls", len(rows), flush=True)


def deep(audit, n, nested):
    text = ref.deep(n, nested)
    tokens = v.Parser(text).items
    decls = {}
    links = [0] * len(tokens)
    for i, (word, _) in enumerate(tokens):
        if word in ("jobs", "h") or word.startswith("v"):
            links[i] = decls.setdefault(word, i + 1)
        if word == "let":
            links[i] = 2
    assert tokens[1][0] == "Job" and links.count(2) == n
    uses = [i for i, (word, _) in enumerate(tokens) if word == "v0"]
    assert len(uses) == 3 and len(decls) == n + 2
    links[uses[-1]] = 0
    if n <= 8:
        assert links == ref.Reference(text).targets
    peak = guard.bounded(audit, text, links, True)
    print("depth" if nested else "width", n, "tokens", len(tokens), "peak", peak)


def limits(runners, smoke):
    audit = old.Audit(runners)
    for text in chain(ref.directed(), cases.directed()):
        guard.bounded(audit, text, ref.Reference(text).targets, True)
    for n in (8, 128 if smoke else 4096):
        for nested in (True, False):
            deep(audit, n, nested)
        text = ref.chain(n)
        p = ref.Reference(text)
        assert list(p.sites.values()) == [p.entities["Job"]]
        guard.bounded(audit, text, p.targets, True)
    rejected = 0
    for text in cases.excluded():
        try:
            ref.Reference(text)
        except guard.Outside:
            n = len(v.Parser(text).items)
            audit.send(text, n, n, 24)
            rejected += 1
        else:
            raise AssertionError(text)
    assert rejected == 12
    audit.report("limits outside 12")


def verify(name, cases, control, runners, consumer):
    docs = iter(cases)
    counts, result, answers = Counter(), sha256(), sha256()
    while block := list(islice(docs, 128)):
        refs = [ref.Reference(text) for text in block]
        batch = [(text, len(p.items), len(p.items)) for text, p in zip(block, refs, strict=True)]
        _, raw = old.execute(runners, batch)
        _, base = old.execute(control, batch)
        result.update(raw)
        rows = []
        for text, p, a, b in zip(block, refs, old.unpack(base, len(block)),
                                 old.unpack(raw, len(block)), strict=True):
            assert a[:2] == b[:2] == (0, len(p.items) - 1) and a[3] == b[3]
            assert list(a[2]) == p.plain
            assert list(b[2]) == p.targets, (name, text[:400], p.sites)
            for i, target in p.sites.items():
                assert a[2][i] == 0
                counts["sites"] += 1
                if target:
                    assert p.items[target - 2][0] == "entity"
                    counts["facts"] += 1
            rows.append((text, b[2]))
        expected = consumer.reply("stock", rows)
        actual = consumer.reply("bound", rows)
        for text, left, right in zip(block, expected, actual, strict=True):
            assert left == right, (name, text[:400], left, right)
            answers.update(json.dumps(right).encode() + b"\n")
            counts["sources"] += 1
            counts[left[0][0]] += 1
            counts["ir_" + left[1][0]] += 1
    print(name, dict(sorted(counts.items())), result.hexdigest(), answers.hexdigest(), flush=True)
    return counts


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--kits", type=Path, nargs=2)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        before = guard.build(root, guard_patch.program, args)
        after = guard.build(root, patch.program, args)
        consumer = Consumer(root)
        six = [(v.HERE.parents[1] / path).read_text() for path in cases.SIX]
        c = verify("six", six, before, after, consumer)
        assert c["facts"] == c["sites"] == 10 and c["ok"] == c["ir_ok"] == 6
        print("prior 0/10 facts 10/10", flush=True)
        consumer.controls()
        limits(after, args.smoke)
        c = verify("directed", chain(ref.directed(), cases.directed()), before, after, consumer)
        assert c["sources"] == 60 and all(c[k] for k in ("ok", "E_ENTITY", "E_TYPE", "E_MOVE"))
        if args.smoke:
            return
        parsed, syntax = [], 0
        for path, text in ref.files():
            try:
                ref.Reference(text)
            except v.Error as err:
                assert err.code == "E_SYNTAX", path
                syntax += 1
            else:
                parsed.append(text)
        assert (len(parsed), syntax) == (121, 2)
        c = verify("files", parsed, before, after, consumer)
        assert c["facts"] == c["sites"] == 10
        c = verify("matrix", ref.matrix(), before, after, consumer)
        assert c["sources"] == 6144 and c["facts"] == 4224 and c["sites"] == 9216
        assert (c["ok"], c["E_ENTITY"], c["E_TYPE"], c["E_MOVE"]) == (380, 1344, 4296, 124)
        c = verify("earlier", cases.matrix(), before, after, consumer)
        assert c["sources"] == 3000


if __name__ == "__main__":
    main()
