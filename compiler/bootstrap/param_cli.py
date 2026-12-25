"""Cross-check a complete private installation with actual parameter field targets."""

from argparse import ArgumentParser
from itertools import chain
from pathlib import Path
import resource
import tempfile

import member_cases
import member_cli
import member_host
import order_check
import param_cases
import param_fields
import param_host
import param_patch
import snapshot_cli as cli
import snapshot_run


def install(root, keys, sanitize=False):
    return cli.install(root, keys, sanitize, control=member_host, candidate=param_host,
                       marker=b"fn_parameter_record(")


def modules():
    return param_fields.ordered(), param_patch.ordered(order_check.program())


def inputs(smoke):
    extra = [*param_fields.directed(), *modules(), *(s for _, s, _ in param_cases.programs()),
             param_cases.writes(16), param_cases.repeated(16), param_fields.wide(16)]
    assert len(extra) == 38
    return chain(member_cli.inputs(smoke), extra, () if smoke else param_fields.matrix())


def tables(root, envs, smoke):
    count = member_cli.compare_tables(root, envs, inputs(smoke), param_fields.Reference)
    assert count["sources"] == (108 if smoke else 7212)


def extra(compare, smoke):
    member_cli.extra(compare, smoke)
    for text in (param_cases.writes(16), param_cases.repeated(16), param_fields.wide(16)):
        assert compare(text, ("--inspect", "--compact-json"))[0] == "ok"
        assert compare(text, ("--emit-c", "--opt-ir"))[0] == "ok"
    for focus in ("first", "f"):
        result = compare("fn first(){missing()}\n" + param_cases.writes(1),
                         ("--inspect", "--partial", "--compact-json", "--focus", focus))
        assert result[0] == "E_UNKNOWN" and result[2]
    if not smoke:
        for text in param_fields.directed():
            compare(text)
            compare(text, ("--inspect", "--opt-ir", "--compact-json"))
        for text in modules():
            for option in ("--emit-c", "--inspect"):
                for flags in ((), ("--opt-ir",)):
                    assert compare(text, (option, *flags))[0] == "ok"
        for text in (param_cases.writes(512), param_cases.repeated(512), param_fields.wide(512)):
            assert compare(text)[0] == "ok"


def check(root, smoke, sanitize):
    keys = ("python", cli.OLD[0], cli.NEW[0]) if smoke else cli.KEYS
    envs = install(root, keys, sanitize)
    member_cli.controls(root, envs, builder=param_host)
    tables(root, envs, smoke)
    cli.commands(root, envs, smoke, sanitize, base=param_fields.BASE, size=126, extra=extra)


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
            snapshot_run.run(root, install=install, traps={"divisor": "3:8"},
                             extra=(*member_cases.programs(), *param_cases.programs()))
        else:
            check(root, args.smoke, args.sanitize)
