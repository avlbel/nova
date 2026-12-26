"""Cross-check the by-value B4 installation against Python and result_host."""

from argparse import ArgumentParser
from itertools import chain
from pathlib import Path
import resource
import tempfile

import let_cli
import member_cli
import order_check
import result_cli
import result_examples
import result_fields
import result_host
import snapshot_cli as cli
import snapshot_run
import value_examples as examples
import value_fields as fields
import value_host
import value_patch


def install(root, keys, sanitize=False):
    return cli.install(root, keys, sanitize, control=result_host, candidate=value_host,
                       marker=b"fn_value_locals(")


def module():
    return value_patch.ordered(order_check.program())


def extra(compare, smoke):
    result_cli.extra(compare, smoke)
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


def inputs(smoke):
    yield from let_cli.inputs(smoke)
    for model, demo, source in ((result_fields, result_examples, result_cli.module),
                                 (fields, examples, module)):
        yield from model.directed()
        yield source()
        yield from demo.shapes(16)
        for _, text, _ in demo.programs():
            yield text
        if not smoke:
            yield from model.matrix()


def check(root, smoke, sanitize):
    keys = ("python", cli.OLD[0], cli.NEW[0]) if smoke else cli.KEYS
    envs = install(root, keys, sanitize)
    member_cli.controls(root, envs, builder=value_host)
    counts = member_cli.compare_tables(root, envs, inputs(smoke), fields.Reference)
    assert counts["sources"] == (270 if smoke else 11102)
    cli.commands(root, envs, smoke, sanitize, base=result_cli.BASE, size=129, extra=extra)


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
                             traps={**let_cli.TRAPS, "resultFirst": "7:13", "resultUnused": "7:17",
                                    "resultWrite": "9:9", "valueFirst": "5:9", "valueDivisor": "6:9",
                                    "valueUnused": "7:38"},
                             extra=(*let_cli.programs(), *result_examples.programs(), *examples.programs()))
        else:
            check(root, args.smoke, args.sanitize)
