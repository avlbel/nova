"""Resolve only direct members of snapshots, leaving every earlier link intact."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import chain, islice
from pathlib import Path
import tempfile

import bind_check
import guard_cases
import guard_check
import names_check
import snapshot_patch
import snapshot_ref
from syntax01 import Error, Node, Parser

HERE = Path(__file__).resolve().parent
BASE = "77a44d49232cbb293034673f7a3e6ba90a239eae"


class Reference(snapshot_ref.Reference):
    def __init__(self, source):
        self.reads = []
        super().__init__(source)
        self.before = self.targets.copy()
        self.resolve(self.sites)

    def resolve(self, sites):
        fields = {}
        for name, lo, hi, _, body, _ in self.tree.heads:
            if not body and self.items[name][0] in self.entities:
                fields[name + 1] = {self.items[i][0]: i + 1 for i, _, _ in self.tree.spans[lo:hi]}
        self.fields = {}
        for receiver, word in self.reads:
            let = self.before[receiver] - 2
            entity = sites.get(let)
            if not entity:
                continue
            at = receiver + 1
            while self.items[at][0] == ")":
                at += 1
            assert self.items[at][0] == "." and self.items[at + 1][0] == word
            assert self.before[at + 1] == 0
            self.fields[at + 1] = self.targets[at + 1] = fields[entity].get(word, 0)

    def expression(self, env, x, fn):
        if isinstance(x, Node) and x.op == "field" and x.args[0].op == "id":
            self.reads.append((self.indices[x.args[0].pos], x.args[1]))
        super().expression(env, x, fn)


def program():
    source = snapshot_patch.program()
    end = "                       &stmts, &nodes, &mut targets, &mut local)"
    call = """
        snapshot_fields(text, &tokens, &codes, &heads, &fields, &nodes, &mut targets, &mut local)"""
    return snapshot_patch.change(source, end, end + call) + (HERE / "snapshot_fields.nova").read_text()


def six():
    return [(HERE.parents[1] / path).read_text() for path in guard_cases.SIX]


def directed():
    for body in (
        "if let x=a[h] && let y=b[q]{return x.cost+y.cost}",
        "if let x=a[h] && x.cost>0{return ((x)).cost}",
        "while let x=b[q]{return x.cost}",
        "if let x=a[h]{return x.unknown}",
        "if let x=a[h]{return x.cost.unknown}",
        "if let x=a[h]{return x.cost()}",
        "if let x=a[h]{return x.cost}else{return x.cost}",
        "if let x=a[h]{let y=x\nreturn y.cost}",
        "if let x=a[h]{return x.cost}\nif let x=b[q]{return x.cost}",
        "if let x=a[h]{if let x=b[q]{return x.cost}}",
        "if let x=a[h]{return (x).cost}\nreturn x.cost",
        "if let x=a[h]{return missing(x.cost)+x.wrong}",
        "if let x=a[h]{let z=x.cost\nreturn z}",
        "if let x=b[q]{b.delete(q)\nreturn x.cost}",
    ):
        yield snapshot_ref.example(body)
    left, right = names_check.collision()
    yield snapshot_ref.example(f"if let x=a[h]{{return x.{left}+x.{right}}}").replace(
        " cost: i32", f" {left}: i32\n {right}: i32"
    )


def large(n):
    fields = "".join(f" f{i}:i32\n" for i in range(n))
    body = "".join(f"let v{i}=x.f{n-1-i}\n" for i in range(n))
    return snapshot_ref.example("if let x=a[h]{\n" + body + "return x.key}").replace(
        " cost: i32", fields, 1
    )


def compare(label, docs, before, after, consumer=None, *, reference=Reference):
    counts, digest = Counter(), sha256()
    texts = iter(docs)
    while block := list(islice(texts, 64)):
        refs = [reference(text) for text in block]
        batch = [(text, len(p.items), len(p.items)) for text, p in zip(block, refs, strict=True)]
        data, base = bind_check.execute(before, batch)
        _, got = bind_check.execute(after, batch)
        digest.update(data)
        digest.update(got)
        rows = []
        for source, p, a, b in zip(block, refs, bind_check.unpack(base, len(block)),
                                   bind_check.unpack(got, len(block)), strict=True):
            assert a[:2] == b[:2] == (0, len(p.items) - 1) and a[3] == b[3]
            assert list(a[2]) == p.before
            if list(b[2]) != p.targets:
                i = next(i for i, t in enumerate(b[2]) if t != p.targets[i])
                raise AssertionError((label, source[:180], p.items[i], b[2][i], p.targets[i]))
            for i, target in p.fields.items():
                assert not a[2][i]
                counts["resolved" if target else "missing"] += 1
            counts["sources"] += 1
            rows.append((source, b[2]))
        if consumer:
            stock = consumer.reply("stock", rows)
            bound = consumer.reply("bound", rows)
            for p, x, y in zip(refs, stock, bound, strict=True):
                assert x == y, (label, x, y)
                if x[0][0] == x[1][0] == "ok":
                    found = sum(bool(v) for v in p.fields.values())
                    counts["accepted_fields"] += found
                    counts["accepted_with_fields"] += int(bool(found))
                counts[x[0][0]] += 1
                counts["ir_" + x[1][0]] += 1
    print(label, dict(sorted(counts.items())), digest.hexdigest(), flush=True)
    return counts


def limits(before, after, *, reference=Reference, extra=()):
    docs = ["", "fn empty(){}", *directed(), large(128), *extra]
    cases = []
    for source in docs:
        p = reference(source)
        n = len(p.items)
        _, raw = bind_check.execute(before, [(source, n, n)])
        (_, _, _, high), = bind_check.unpack(raw, 1)
        for limit, space in sorted({(0, n), (n-1, n), (n, 0), (n, max(high-1, 0)), (n, high)}):
            cases.append((source, limit, space))
    for source in guard_cases.excluded():
        n = len(Parser(source).items)
        cases.append((source, n, n))
    _, a = bind_check.execute(before, cases)
    _, b = bind_check.execute(after, cases)
    counts = Counter()
    for (source, _, _), x, y in zip(cases, bind_check.unpack(a, len(cases)),
                                  bind_check.unpack(b, len(cases)), strict=True):
        assert x[:2] == y[:2] and x[3] == y[3]
        counts[x[0]] += 1
        if x[0]:
            assert x == y and not y[2]
        else:
            p = reference(source)
            assert list(x[2]) == p.before and list(y[2]) == p.targets
    assert counts[24] == 12 and counts[9] and counts[0]
    print("limits", dict(sorted(counts.items())), sha256(b).hexdigest(), flush=True)


def run(root, args):
    import snapshot_check

    before = guard_check.build(root, snapshot_patch.program, args)
    after = guard_check.build(root, program, args)
    if args.sanitize:
        for runner in (*before.values(), *after.values()):
            data = runner.read_bytes()
            assert b"__asan_" in data and b"__ubsan_" in data
    consumer = snapshot_check.Consumer(root)
    c = compare("six", six(), before, after, consumer)
    assert c["resolved"] == 44 and not c["missing"] and c["ok"] == c["ir_ok"] == 6
    print("before 0/44 after 44/44", flush=True)
    cases = chain(directed(), snapshot_ref.directed(), guard_cases.directed())
    c = compare("directed", cases, before, after, consumer)
    assert c["missing"] and all(c[k] for k in ("ok", "E_TYPE", "E_MOVE", "E_ENTITY"))
    limits(before, after)
    if args.smoke:
        return
    parsed, syntax = [], 0
    for _, text in snapshot_ref.files(BASE, 124):
        try:
            Reference(text)
        except Error as e:
            assert e.code == "E_SYNTAX"
            syntax += 1
        else:
            parsed.append(text)
    assert syntax == 2 and len(parsed) == 122
    compare("files", parsed, before, after, consumer)
    c = compare("matrix", snapshot_ref.matrix(), before, after, consumer)
    assert c["sources"] == 6144 and 0 < c["accepted_fields"] < c["resolved"]
    c = compare("wide", [large(n) for n in (1, 128, 4096)], before, after)
    assert c["resolved"] == 1 + 128 + 4096 + 3
    c = compare("long", [snapshot_ref.chain(n) for n in (1, 128, 4096)], before, after)
    assert c["resolved"] == 3


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--kits", type=Path, nargs=2)
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), opt.parse_args())
