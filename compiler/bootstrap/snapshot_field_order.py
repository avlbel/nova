"""Field-name links must not turn into calls, even with matching function names."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import chain, islice
from pathlib import Path
import tempfile

import names_check
import order_check
import snapshot_cli
import snapshot_fields as fields
import snapshot_patch
import snapshot_ref


def expected(p):
    # The independent lexical oracle distinguishes identifier callees from
    # member accesses. Preserve repeated edges and compare the DFS separately.
    names = [p.items[i][0] for i, *_ in p.tree.heads]
    by_name = {name: i for i, name in enumerate(names)}
    calls = {name: [] for name in names}
    for site in p.calls.values():
        name = p.items[site][0]
        if name in p.functions:
            calls[p.functions_by_id[site]].append(name)
    ranges, edges = [], []
    for name in names:
        start = len(edges)
        edges.extend(by_name[x] for x in sorted(calls[name]))
        ranges.append((start, len(edges)))
    events = [(kind, p.functions[name] - 1) for kind, name in snapshot_cli.Schedule(p).events]
    return ranges, edges, events


def collisions():
    for body in (
        "if let x=a[h]{return x.cost}",
        "if let x=a[h]{return x.cost()}",
        "if let x=a[h]{return cost()+x.cost+cost()}",
        "if let x=a[h]{return x.cost+f(a,b,h,q,flag)}",
        "if let x=b[q]{return missing(x.cost)+cost()}",
    ):
        yield snapshot_ref.example(body) + "\nfn cost()->i32{return 1}\n"


def run(root, args, *, before=snapshot_patch.program, after=fields.program,
        reference=fields.Reference, inputs=None):
    order = (fields.HERE / "order.nova").read_text()
    runners = {}
    for key, program in (("before", before), ("after", after)):
        folder = root / key
        folder.mkdir()
        runners[key] = names_check.build(folder, args.smoke, args.sanitize,
                                        lambda program=program: program() + order, "order_probe.c")
        if args.sanitize:
            for path in runners[key].values():
                data = path.read_bytes()
                assert b"__asan_" in data and b"__ubsan_" in data
    docs = inputs if inputs is not None else chain(
        collisions(), fields.six(), fields.directed(), snapshot_ref.directed(),
        snapshot_cli.cycles(), () if args.smoke else snapshot_ref.matrix())
    stats, digest = Counter(), sha256()
    while rows := list(islice(docs, 64)):
        refs = [reference(text) for text in rows]
        batch = [(text, (len(p.items),) * 3) for text, p in zip(rows, refs, strict=True)]
        data, base = order_check.execute(runners["before"], batch)
        _, actual = order_check.execute(runners["after"], batch)
        assert base == actual
        digest.update(data)
        digest.update(actual)
        for p, reply in zip(refs, order_check.unpack(actual, batch), strict=True):
            status, at, ranges, edges, events = reply
            assert not status
            assert ([(r[0], r[1]) for r in ranges], edges, events) == expected(p)
            cycle = bool(events and events[-1][0] == 3)
            assert at == (events[-1][1] if cycle else 0)
            stats.update(sources=1, edges=len(edges), events=len(events), cycles=int(cycle),
                         fields=sum(bool(i) for i in p.fields.values()))
    assert stats["cycles"] and stats["edges"] and stats["fields"]
    print("order", dict(sorted(stats.items())), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), opt.parse_args())
