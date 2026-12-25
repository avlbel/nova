"""Differential checks of the isolated B4 snapshot field consumer."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import chain, islice
import json
from pathlib import Path
import resource
import subprocess as sp
import sys
import tempfile

import member_cases as cases
import member_host
import snapshot_cli as cli
import snapshot_fields as fields
import snapshot_host
import snapshot_ref
import snapshot_run

BASE = "8415cdde1d994eb06d8ac34fd25eeccaa651c7ab"
PROBE = (cli.HERE / "member_child.py").read_text()
SEMANTICS = (cli.HERE / "bind_child.py").read_text()


def install(root, keys, sanitize=False):
    return cli.install(root, keys, sanitize, control=snapshot_host, candidate=member_host,
                       marker=b"fn_snapshot_fields(")


def controls(root, envs, *, builder=member_host):
    for key in cli.NEW:
        if key not in envs:
            continue
        folder = root / key
        before = (folder / "nova01.py").read_bytes()
        try:
            builder.build(folder)
        except FileExistsError:
            assert (folder / "nova01.py").read_bytes() == before
        else:
            raise AssertionError("existing folder")
        p = sp.run([sys.executable, "-S", "-c", PROBE], cwd=folder, env=envs[key],
                   text=True, input=json.dumps(cases.controls()), capture_output=True, timeout=60)
        assert not p.returncode and not p.stderr and p.stdout.startswith("controls 9 23 "), (
            p.stdout, p.stderr[-500:])
        print(key, p.stdout.strip(), flush=True)


def inputs(smoke):
    return chain(fields.six(), fields.directed(), snapshot_ref.directed(), cli.cycles(),
                  cases.controls(), [cases.nested(), cases.mixed(16), cases.payload(16)],
                  () if smoke else snapshot_ref.matrix())

def tables(root, envs, smoke):
    count = compare_tables(root, envs, inputs(smoke), fields.Reference)
    assert count["sources"] == (70 if smoke else 6214)


def compare_tables(root, envs, texts, reference):
    count, digest = Counter(), sha256()
    while block := list(islice(texts, 256)):
        data = "".join(json.dumps(s) + "\n" for s in block)
        rows = "".join(json.dumps([s, None]) + "\n" for s in block)
        expected = {False: [], True: []}
        for source in block:
            ref = reference(source)
            events = cli.Schedule(ref).events
            for key, targets in ((False, ref.before), (True, ref.targets)):
                expected[key].append(sha256(json.dumps([events, targets]).encode()).hexdigest())
            count["fields"] += sum(bool(x) for x in ref.fields.values())
        for key, env in envs.items():
            if key != "python":
                got = cli.child(root, key, env, data)
                assert got == expected[key in cli.NEW], key
            p = sp.run([sys.executable, "-S", "-c", SEMANTICS, "normal"], cwd=root / key, env=env,
                       text=True, input=rows, capture_output=True, timeout=180)
            assert not p.returncode and not p.stderr, (key, p.stderr[-600:])
            if key == "python":
                oracle = p.stdout
                digest.update(oracle.encode())
                for line in oracle.splitlines():
                    direct, ir = json.loads(line)
                    count["direct_" + direct[0]] += 1
                    count["ir_" + ir[0]] += 1
            else:
                for s, x, y in zip(block, oracle.splitlines(), p.stdout.splitlines(), strict=True):
                    assert x == y, (key, s[:200], x, y)
        digest.update("".join(expected[True]).encode())
        count["sources"] += len(block)
        if count["sources"] % 1024 == 0:
            print("tables", count["sources"], flush=True)
    print("verified", dict(sorted(count.items())), digest.hexdigest(), flush=True)
    return count


def extra(compare, smoke):
    for text in (cases.mixed(2), cases.payload(16), cases.nested()):
        assert compare(text, ("--inspect", "--compact-json"))[0] == "ok"
        assert compare(text, ("--emit-c", "--opt-ir"))[0] == "ok"
    # A missing callee and a valid independent snapshot function. In recovery
    # a second error must suppress all partial answers without replacing the first.
    text = "fn first(){missing()}\n" + cases.mixed(1)
    for suffix in ("", "fn second(){second()}"):
        for focus in ((), ("--focus", "f"), ("--focus", "first")):
            reply = compare(text + suffix, ("--inspect", "--partial", "--compact-json", *focus))
            assert reply[0] == "E_UNKNOWN" and bool(reply[2]) != bool(suffix)
            if not suffix:
                data = json.loads(reply[2])
                assert ("f" in data["checked"]) == ("first" not in focus)
                assert ("first" in data["unknown"]) == ("f" not in focus)
    if not smoke:
        for text in chain(fields.directed(), cases.controls()):
            compare(text)
            compare(text, ("--inspect", "--opt-ir", "--compact-json"))
        for text in (cases.payload(512), cases.mixed(512), cases.payload(512, access=False)):
            assert compare(text)[0] == "ok"


def check(root, smoke, sanitize):
    keys = ("python", cli.OLD[0], cli.NEW[0]) if smoke else cli.KEYS
    envs = install(root, keys, sanitize)
    controls(root, envs)
    tables(root, envs, smoke)
    cli.commands(root, envs, smoke, sanitize, base=BASE, size=125, extra=extra)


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
            snapshot_run.run(root, install=install, extra=tuple(cases.programs()))
        else:
            check(root, args.smoke, args.sanitize)
