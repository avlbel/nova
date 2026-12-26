"""Shared differential runner for incremental B4 field profiles."""

from argparse import ArgumentParser
from itertools import chain
from pathlib import Path
import tempfile

import copy_fields
import guard_check
import param_fields
import snapshot_check
import snapshot_field_order
import snapshot_fields as direct
import snapshot_ref
from syntax01 import Error


def run(root, args, old, new):
    before = guard_check.build(root, old.program, args)
    after = guard_check.build(root, new.program, args)
    if args.sanitize:
        for runner in (*before.values(), *after.values()):
            data = runner.read_bytes()
            assert b"__asan_" in data and b"__ubsan_" in data
    consumer = snapshot_check.Consumer(root)

    def check(label, docs):
        return direct.compare(label, docs, before, after, consumer, reference=new.Reference)

    c = check("owners", [new.TWO])
    assert c["accepted_fields"] == c["resolved"] == len(set(new.Reference(new.TWO).fields.values())) == 2
    print("two owners 2", flush=True)
    c = check("directed", new.directed())
    assert all(c[k] for k in ("ok", "missing", "E_TYPE", "E_UNKNOWN", "E_MUT", "E_MOVE", "E_CYCLE"))
    direct.limits(before, after, reference=new.Reference, extra=new.directed())
    if args.smoke:
        return
    docs = []
    for _, text in snapshot_ref.files(copy_fields.BASE, 125):
        try:
            new.Reference(text)
        except Error as e:
            assert e.code == "E_SYNTAX"
        else:
            docs.append(text)
    assert len(docs) == 123
    c = check("coverage", docs)
    assert c["accepted_fields"] == new.ADDED and c["accepted_with_fields"] == new.FILES
    if hasattr(new, "generator"):
        new.generator(check)
    check("previous", old.directed())
    check("candidate", [new.program()])
    c = check("matrix", new.matrix())
    assert c["sources"] == new.CASES and 0 < c["accepted_fields"] < c["resolved"]
    c = direct.compare("wide", [new.wide(n) for n in (1, 128, 4096)], before, after, reference=new.Reference)
    assert c["resolved"] == 1 + 128 + 4096


def main(old, new):
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--sanitize", action="store_true")
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--kits", type=Path, nargs=2)
    mode.add_argument("--order", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        if args.order:
            inputs = chain(new.directed(), snapshot_field_order.collisions(), direct.six(),
                           [param_fields.ordered(), new.program()], () if args.smoke else new.matrix())
            snapshot_field_order.run(Path(work), args, before=old.program, after=new.program,
                                     reference=new.Reference, inputs=inputs)
        else:
            run(Path(work), args, old, new)
