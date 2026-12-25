"""Exercise the five installed compilers on immutable copies and prior cases."""

from argparse import ArgumentParser
from itertools import chain
from pathlib import Path
import resource
import tempfile

import indexed_cli
import indexed_examples
import indexed_host
import let_examples as examples
import let_fields as fields
import let_host
import let_patch
import member_cases
import member_cli
import order_check
import param_cases
import snapshot_cli as cli
import snapshot_run

BASE = "5e808c343a7b3c887ab0ca980cc81b36bf950e24"


def install(root, keys, sanitize=False):
    return cli.install(root, keys, sanitize, control=indexed_host, candidate=let_host,
                       marker=b"fn_indexed_locals(")


def module():
    return let_patch.ordered(order_check.program())


def shapes(n):
    return [fn(n) for fn in (examples.repeated, examples.changes, examples.nested, examples.annotated)]


def extra(compare, smoke):
    indexed_cli.extra(compare, smoke)
    for text in shapes(16):
        for flags in (("--inspect", "--compact-json"), ("--emit-c", "--opt-ir")):
            assert compare(text, flags)[0] == "ok"
    for focus in ("first", "f"):
        result = compare("fn first(){missing()}\n" + examples.repeated(1),
                         ("--inspect", "--partial", "--compact-json", "--focus", focus))
        assert result[0] == "E_UNKNOWN" and result[2]
    if not smoke:
        for text in fields.directed():
            compare(text)
            compare(text, ("--inspect", "--opt-ir", "--compact-json"))
        for option in ("--emit-c", "--inspect"):
            for flags in ((), ("--opt-ir",)):
                assert compare(module(), (option, *flags))[0] == "ok"
        for text in shapes(512):
            assert compare(text)[0] == "ok"


def check(root, smoke, sanitize):
    keys = ("python", cli.OLD[0], cli.NEW[0]) if smoke else cli.KEYS
    envs = install(root, keys, sanitize)
    member_cli.controls(root, envs, builder=let_host)
    docs = chain(indexed_cli.inputs(smoke), fields.directed(), [module()], shapes(16),
                 (s for _, s, _ in examples.programs()), () if smoke else fields.matrix())
    count = member_cli.compare_tables(root, envs, docs, fields.Reference)
    assert count["sources"] == (177 if smoke else 9105)
    cli.commands(root, envs, smoke, sanitize, base=BASE, size=129, extra=extra)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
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
                             traps={"divisor": "3:8", "emptyIndex": "3:9", "innerIndex": "4:11",
                                    "rhs": "3:13", "emptyCopy": "3:8", "unusedCopy": "3:8",
                                    "oldDivisor": "5:9"},
                             extra=(*member_cases.programs(), *param_cases.programs(),
                                    *indexed_examples.programs(), *examples.programs()))
        else:
            check(root, args.smoke, args.sanitize)
