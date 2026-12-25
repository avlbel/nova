"""Cross-check full B4 installations, packed tables and the actual commands."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import chain
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import guard_cases as cases
from guard_cli import CHECK, OLD, NEW, KEYS, signature
import guard_host
import host
import order_ref
import snapshot_host
import snapshot_ref as ref

BASE = "a3115a35ad5c9e4a381036fd8b77739464aa49ad"
HERE = Path(__file__).resolve().parent
PROBE = (HERE / "snapshot_child.py").read_text()


def install(root, keys, sanitize=False, *, control=guard_host, candidate=snapshot_host,
            marker=b"fn_snapshot_types("):
    envs = {}
    for key in keys:
        folder = root / key
        envs[key] = dict(os.environ, PYTHONHASHSEED="0")
        if key == "python":
            host.build(folder, None)
            continue
        _, cc = key.split("-")
        module = candidate if key in NEW else control
        module.build(folder, cc, sanitize)
        if sanitize:
            envs[key].update(host.instrument(cc))
            envs[key]["PYTHONHASHSEED"] = "0"
            lib, = folder.glob("_nova_parse*.so")
            assert b"__asan_" in lib.read_bytes() and b"__ubsan_" in lib.read_bytes()
        parser = (folder / "parser.c").read_bytes()
        assert b"fn_bind_guard(" in parser
        assert (marker in parser) == (key in NEW)
        print("parser", key, len(parser), sha256(parser).hexdigest(), flush=True)
    for name in ("bootstrap.c", "definitions.c", "parser.c"):
        for group in ((NEW, OLD) if name == "parser.c" else (NEW + OLD,)):
            assert len({(root / key / name).read_bytes() for key in group if key in keys}) <= 1
    return envs


def cycles():
    for body in ("return select(a,h)", "return again(a,h)", "return missing(a,h)",
                 "if flag{return 2}", "let make=b\nlet s=make(3)\nif let y=s[h]{return y.cost}"):
        yield ref.example("if let x=a[pick(h)]{return x.cost}\n" + body) + """
fn pick(h:Job?)->Job?{return h}
""" + (
            "fn select(a:&Store<Job>,h:Job?)->i32{if let x=a[h]{return select(a,h)}\nreturn 0}"
            if "select" in body else
            "fn again(a:&Store<Job>,h:Job?)->i32{if let y=a[h]{return other(a,h)}\nreturn 0}\n"
            "fn other(a:&Store<Job>,h:Job?)->i32{return again(a,h)}" if "again" in body else ""
        )


class Schedule(order_ref.Schedule):
    def __init__(self, p):
        self.names = {name: name for name in p.functions}
        graph = {name: set() for name in p.functions}
        for site in p.calls.values():
            name = p.items[site][0]
            if name in graph:
                graph[p.functions_by_id[site]].add(name)
        self.events = list(self.walk({k: sorted(v) for k, v in graph.items()}))


def child(root, key, env, data, *args):
    run = sp.run([sys.executable, "-S", "-c", PROBE, *args], env=env, input=data, text=True,
                 cwd=root / key, capture_output=True, timeout=180)
    assert not run.returncode and not run.stderr, (key, run.stderr[-700:])
    return run.stdout.splitlines()


def tables(root, envs, smoke):
    controls = "facts Job Task controls 2"
    source = next(ref.directed())
    for key in NEW:
        if key in envs:
            assert child(root, key, envs[key], source, "controls") == [controls]
    print(controls, flush=True)
    docs = list(chain(ref.directed(), cases.directed(), cycles()))
    if not smoke:
        docs.extend(ref.matrix())
    expected = {False: [], True: []}
    for text in docs:
        p = ref.Reference(text)
        events = Schedule(p).events
        for new, targets in ((False, p.plain), (True, p.targets)):
            row = json.dumps([events, targets]).encode()
            expected[new].append(sha256(row).hexdigest())
    data = "".join(json.dumps(s) + "\n" for s in docs)
    for key, env in envs.items():
        if key == "python":
            continue
        got = child(root, key, env, data)
        for i, (a, b) in enumerate(zip(got, expected[key in NEW], strict=True)):
            assert a == b, (key, i, docs[i][:300])
    print("order", len(docs), sha256("".join(expected[True]).encode()).hexdigest(), flush=True)


def execute(folder, flags, env):
    cmd = [sys.executable, "-S", "nova01.py", "--library", *flags,
           "--diagnostics=json", "sample.nova"]
    run = sp.run(cmd, env=env, cwd=folder, capture_output=True, timeout=60)
    out, err = run.stdout, run.stderr
    assert run.returncode in (0, 1), (cmd, folder, run.returncode, err[-600:])
    if run.returncode:
        diagnostic = json.loads(err)
        code = diagnostic["code"]
        assert code.startswith("E_") and diagnostic["source"] == "sample.nova"
        assert not out or ("--partial" in flags and code == "E_UNKNOWN")
    else:
        assert not err and (bool(out) == ("--check" not in flags)), (cmd, err[:500])
        code = "ok"
    return code, run.returncode, out, err


def check(root, smoke, sanitize):
    keys = ("python", OLD[0], NEW[0]) if smoke else KEYS
    envs = install(root, keys, sanitize)
    try:
        snapshot_host.build(root / NEW[0])
    except FileExistsError:
        pass
    else:
        raise AssertionError("existing folder")
    tables(root, envs, smoke)
    commands(root, envs, smoke, sanitize)


def commands(root, envs, smoke, sanitize, *, base=BASE, size=124, extra=None):
    counts, digest = Counter(), sha256()

    def compare(source, flags=CHECK, outside=False):
        replies = {}
        for key, env in envs.items():
            (root / key / "sample.nova").write_text(source)
            reply = execute(root / key, flags, env)
            replies[key] = reply
            digest.update(signature(reply).encode())
            if key != "python":
                expected = replies[OLD[0]] if outside else replies["python"]
                assert reply == expected, (key, flags, source[:240], reply[3][:200], expected[3][:200])
        assert (replies[OLD[0]][0] == "E_B4") == outside
        assert replies["python"][0] != "E_B4"
        counts[replies["python"][0]] += 1
        return replies["python"]

    six = {}
    for path, source in ref.files(base, size):
        if path in cases.SIX:
            six[path] = source
        if not (smoke or sanitize) or path in cases.SIX:
            answer = compare(source)
            if path in cases.SIX:
                assert answer[0] == "ok"
    assert len(six) == 6
    print("corpus", dict(sorted(counts.items())), "accepted", len(six), flush=True)
    if not smoke:
        for path, source in six.items():
            focus = "main" if path == cases.SIX[0] else "run"
            for flags in (("--emit-c",), ("--emit-c", "--opt-ir"), ("--inspect",),
                          ("--inspect", "--partial", "--focus", focus)):
                assert compare(source, flags)[0] == "ok"
            assert compare(source, ("--backend", "llvm", "--check"))[0] == "E_LLVM_SCOPE"
        for source in chain(ref.directed(), cases.directed()):
            compare(source)
    assert compare("")[0] == "ok"
    for i, source in enumerate(cycles()):
        assert compare(source)[0] == ("E_CYCLE", "E_CYCLE", "E_UNKNOWN", "ok", "ok")[i]
        if i == 2:
            reply = compare(source, ("--inspect", "--partial", "--focus", "f"))
            assert reply[0] == "E_UNKNOWN" and json.loads(reply[2])
    outside = list(cases.excluded())
    assert len(outside) == 12
    for source in outside:
        compare(source, outside=True)
    print("outside", len(outside))
    if extra:
        extra(compare, smoke)
    print("reference", dict(sorted(counts.items())), digest.hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    mode = opt.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--sanitize", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.smoke, args.sanitize)
