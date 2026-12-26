"""Check actual B4 installations on call results as well as previous receivers."""

from argparse import ArgumentParser
from itertools import chain
from pathlib import Path
import resource
import tempfile

import let_cli
import let_host
import member_cli
import order_check
import result_examples as examples
import result_fields as fields
import result_host
import result_patch
import snapshot_cli as cli
import snapshot_run

BASE = "9c1cc11bd23cb941de96c204974804c835715d78"


def install(root, keys, sanitize=False):
    return cli.install(root, keys, sanitize, control=let_host, candidate=result_host,
                       marker=b"fn_result_locals(")


def module():
    return result_patch.ordered(order_check.program())


def extra(compare, smoke):
    let_cli.extra(compare, smoke)
    for text in examples.shapes(16):
        for flags in (("--inspect", "--compact-json"), ("--emit-c", "--opt-ir")):
            assert compare(text, flags)[0] == "ok"
    for focus in ("first", "f"):
        result = compare("fn first(){missing()}\n" + next(examples.shapes(1)),
                         ("--inspect", "--partial", "--compact-json", "--focus", focus))
        assert result[0] == "E_UNKNOWN" and result[2]
    if not smoke:
        for text in fields.directed():
            compare(text)
            compare(text, ("--inspect", "--opt-ir", "--compact-json"))
        for option in ("--emit-c", "--inspect"):
            for flags in ((), ("--opt-ir",)):
                assert compare(module(), (option, *flags))[0] == "ok"
        for text in examples.shapes(512):
            assert compare(text)[0] == "ok"


def check(root, smoke, sanitize):
    keys = ("python", cli.OLD[0], cli.NEW[0]) if smoke else cli.KEYS
    envs = install(root, keys, sanitize)
    member_cli.controls(root, envs, builder=result_host)
    docs = chain(let_cli.inputs(smoke), fields.directed(), [module()], examples.shapes(16),
                 (s for _, s, _ in examples.programs()), () if smoke else fields.matrix())
    count = member_cli.compare_tables(root, envs, docs, fields.Reference)
    assert count["sources"] == (222 if smoke else 9710)
    cli.commands(root, envs, smoke, sanitize, base=BASE, size=129, extra=extra)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--sanitize", action="store_true")
    mode.add_argument("--run", action="store_true")
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        if args.run:
            snapshot_run.run(root, install=install,
                             traps={**let_cli.TRAPS, "resultFirst": "7:13", "resultUnused": "7:17",
                                    "resultWrite": "9:9"},
                             extra=(*let_cli.programs(), *examples.programs()))
        else:
            check(root, args.smoke, args.sanitize)
