"""Differential replay of --ir-split, with branch markers only in the C test copy."""

from collections import Counter
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
import resource
import signal
import tempfile

import emit_host
import host
import snapshot_cli
import snapshot_run
import tree_host
from wide_check import baseline

BASE = "ce61130a244604cff2e37ce95367c8a3a993659f"
HERE = Path(__file__).resolve().parent
STREAM = ("--opt-ir", "--ir-fusion", "stream")
SPLIT = (*STREAM, "--ir-split")
FLAGS = [(), STREAM, SPLIT, (*SPLIT, "--ir-count", "--ir-sum"),
         (*SPLIT, "--no-ir-pack", "--no-compact")]
CC = ("gcc", "clang")


def cases():
    sensor = (HERE.parent / "versus_c/integration/sensor.nova").read_text()
    other = sensor.replace("calibrate", "other")
    yield "sensor", sensor, "ok", {"calibrate"}
    yield "renamed", other, "ok", {"other"}
    call = "fn first(x:&Array<usize>)->usize{return other(x)+calibrate(x)}\n"
    yield "calls", call + sensor + other, "ok", {"calibrate", "other"}
    yield "refuse", sensor.replace("total + alerts", "values.len"), "ok", set()
    yield "empty", "fn ping(){}", "ok", set()
    yield "unknown", sensor.replace("alerts + 1", "unknown()"), "E_UNKNOWN", set()
    yield "cycle", "fn a(){b()}\nfn b(){a()}", "E_CYCLE", set()
    yield "type-first", "fn f(x:Stale){g()}\nfn g(){g()}", "E_TYPE", set()
    yield "unknown-first", "fn f(){ghost()}\nfn g(){g()}", "E_UNKNOWN", set()


def compare(root):
    baseline(root / "before", BASE)
    host.build(root / "after", None)
    dirs = [root / "before", root / "after"]
    for cc, kind in product(CC, ("schedule", "places", "guards", "snapshots")):
        folder = root / (kind + "-" + cc)
        build = tree_host.build if kind == "schedule" else emit_host.build
        build(folder, cc, **{kind: True})
        dirs.append(folder)
        print("installed", folder.name, flush=True)

    env = dict(os.environ, PYTHONHASHSEED="0")
    count, digest = Counter(), sha256()
    for name, source, status, expected in cases():
        for folder in dirs:
            (folder / "sample.nova").write_text(source)
        for flags, mode in product(FLAGS, ("--emit-c", "--inspect")):
            args = (*flags, mode)
            results = [snapshot_cli.execute(folder, args, env) for folder in dirs]
            for folder, result in zip(dirs, results, strict=True):
                assert result == results[0] and result[0] == status, (name, args, folder, result[0])
            count[status] += len(results)
            _, rc, out, err = results[-1]
            digest.update(sha256(out + b"\0" + err).digest())
            if rc or "--ir-split" not in flags:
                continue
            if mode == "--inspect":
                data = json.loads(out)
                applied = {k for k, v in data.items() if v["ir"]["split"]["applied"]}
                assert applied == expected, (name, flags, applied)
            else:
                assert out.count(b"static size_t nova_slow_") == len(expected), (name, flags)
                for k in expected:
                    assert out.count(b"nova_slow_" + k.encode() + b"(") == 2
                if name == "sensor" and flags == SPLIT:
                    sensor = out
        print(name, status, flush=True)
    print("commands", dict(sorted(count.items())), digest.hexdigest(), flush=True)
    return sensor


def driver(case):
    values = [0, 1008, 1009, 564, 565, 567, 2875, 4012, 33]
    lines = ["int main(void) {",
             "size_t samples[]={" + ",".join(map(str, values)) + "};",
             "Array_0_usize a={.data=samples};",
             "NStack *lane=&lanes_Narrow16_usize[0];",
             "if (lane->data) return 1;"]

    def call(n):
        calibrated = [(x % 1009) * 3 + 7 for x in values[:n]]
        expected = sum(calibrated) + sum(x > 1700 for x in calibrated)
        lines.append(f"a.len={n}; if (fn_calibrate(&a)!={expected}) return 2;")
        lines.append("if (!lane->data || lane->depth || lane->top || lane->capacity!=8) return 3;")

    if case == "zero":
        call(0)
        call(0)
    elif case == "exact":
        for n in (8, 8, 1, 0, 7):
            call(n)
    elif case == "full":
        call(1)
        call(9)
    else:
        assert case == "busy"
        call(8)
        lines.append("NFrame held=enter_frame(lane);")
        call(0)
        lines.append("leave_frame(&held);")
    return ("\n".join(lines) + "\nreturn 0;\n}\n").encode()


def runtime(root, c):
    slow = b"static size_t nova_slow_calibrate(Array_0_usize * v_samples) {"
    fast = b"return nova_slow_calibrate(v_samples);"
    assert c.count(slow) == c.count(fast) == 1
    marked = c.replace(slow, slow + b"\nfputc('S', stderr);").replace(
        fast, fast + b"\nfputc('F', stderr);"
    )
    count = Counter()
    for name, markers, error in [
        ("zero", b"SF", b""),
        ("exact", b"SFFFF", b""),
        ("full", b"SS", b"6:9: Nova trap: stack capacity\n"),
        ("busy", b"SS", b"2:5: Nova trap: no free data stack\n"),
    ]:
        for cc, static, san, instrument in product(CC, (False, True), (False, True), (False, True)):
            src = (marked if instrument else c) + driver(name)
            actual = snapshot_run.execute(root, src, cc, static, san)
            expected = (-signal.SIGABRT if error else 0, b"", (markers if instrument else b"") + error)
            assert actual == expected, (name, cc, static, san, instrument, actual, expected)
            count[name] += 1
        print(name, markers.decode(), error.decode().strip() or "ok", flush=True)
    print("programs", dict(sorted(count.items())), sha256(c).hexdigest())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        runtime(root, compare(root))
