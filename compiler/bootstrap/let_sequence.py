"""Replay edits, switching modes and comparing each response to a fresh CLI."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
from random import Random
from statistics import median
import subprocess as sp
import sys
import tempfile

import guard_cases
import host
import let_host
import snapshot_cli as cli

CHILD = Path(__file__).with_name("sequence_child.py").read_text()


def cases():
    source = """struct Cell { value:i32 }
fn read(a:&mut Array<Cell>)->i32{
 let p=a[0]
 a[0].value=3
 return p.value
}"""
    alt = source.replace("value=3", "value=4")
    bad = source.replace("a[0].value=3", "p.value=3")
    boolean = source.replace("i32", "bool").replace("value=3", "value=true")
    broken = "fn first(){missing()}\n" + source
    inspect = ("--inspect", "--compact-json")
    partial = (*inspect, "--partial", "--focus")
    check = ("--check",)
    emit = ("--emit-c",)
    outside = next(iter(guard_cases.excluded()))
    assert len(source.encode()) == len(alt.encode())
    return [
        (source, inspect, "ok"), (source, emit, "ok"), (alt, emit, "ok"),
        (bad, check, "E_MUT"), (source, check, "ok"), (boolean, inspect, "ok"),
        (source, (*inspect, "--opt-ir"), "ok"), (broken, (*partial, "read"), "E_UNKNOWN"),
        (broken, (*partial, "first"), "E_UNKNOWN"), (broken, check, "E_UNKNOWN"),
        ("", check, "ok"), ("fn read(", check, "E_SYNTAX"), (source, (*emit, "--opt-ir"), "ok"),
        (outside, check, None), (source, (*partial, "read"), "ok"),
        (source.replace("a[0]", "a[who()]"), check, "E_UNKNOWN"),
        (source.replace("p.value", "p.wrong"), check, "E_TYPE"),
    ]


def fresh(folder, env, inputs, stock):
    results = []
    for text, flags, expected in inputs:
        (folder / "sample.nova").write_text(text)
        code, status, out, err = cli.execute(folder, flags, env)
        if expected is not None:
            assert code == expected, (text, flags, expected, code)
        else:
            assert (code == "E_B4") == (stock is not None)
        result = status, out, err
        if stock is not None and expected is not None:
            assert stock[len(results)] == result
        results.append(result)
    assert results[1][1] != results[2][1] and results[0][1] != results[5][1]
    assert results[7][1] and results[8][1] and results[7][1] != results[8][1]
    return results


def cycles(n, shuffled, count):
    rng = Random(29448)
    for step in range(count):
        order = list(range(n))
        if shuffled:
            rng.shuffle(order)
        elif step % 2:
            order.reverse()
        yield order + [0]


def verify(folder, env, inputs, expected, key, shuffled, count):
    schedule = list(cycles(len(inputs), shuffled, count))
    payload = json.dumps([[(t, flags) for t, flags, _ in inputs], schedule])
    child = sp.run([sys.executable, "-S", "-c", CHILD], cwd=folder, env=env,
                   input=payload.encode(), capture_output=True, timeout=360)
    assert not child.returncode and not child.stderr, child.stderr[-600:]
    replies = iter(child.stdout.splitlines())
    digest = sha256()
    trace = []
    for step, indices in enumerate(schedule):
        for i in indices:
            line = next(replies)
            actual, status, out, err = json.loads(line)
            assert actual == i and (status, out.encode(), err.encode()) == expected[i], (key, step, i)
            digest.update(line + b"\n")
        rss, fds = json.loads(next(replies))
        assert rss > 0 and fds > 0
        trace.append((rss, fds))
    assert next(replies, None) is None
    label = "shuffle" if shuffled else "alternate"
    print(key, label, len(schedule) * (len(inputs)+1), digest.hexdigest())
    if count == 48:
        for i, unit in enumerate(("rss_kib", "fds")):
            values = [pair[i] for pair in trace]
            a, b = median(values[8:16]), median(values[40:48])
            print(key, label, unit, a, b, b-a, "review", b-a > (8192 if not i else 0))
            print("samples", *values)


def run(root, smoke):
    env = dict(os.environ, PYTHONHASHSEED="0")
    inputs = cases()
    stock = None
    for key in (("python",) if smoke else ("python", "gcc", "clang")):
        folder = root / key
        if key == "python":
            host.build(folder, None)
        else:
            let_host.build(folder, key)
        expected = fresh(folder, env, inputs, stock)
        if key == "python":
            stock = expected
        for shuffled in (False, True):
            verify(folder, env, inputs, expected, key, shuffled, 2 if smoke else 48)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--smoke", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        run(Path(work), args.smoke)
