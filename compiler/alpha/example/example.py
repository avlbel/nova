"""Only the fixed checked libraries and the two A13 targets are executed."""
from collections import Counter
import hashlib
from itertools import product, zip_longest
import json
from pathlib import Path
import random
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parent
sys.path.insert(0, str(LAB / "intent"))
from oracle import answer, goal, hidden, variants
from verify import build, run, ENV


def digest(b):
    return hashlib.sha256(b).hexdigest()


def difference(want, actual):
    if want == actual:
        return "-"
    for i, (a, b) in enumerate(zip_longest(want, actual, fillvalue=256)):
        if a != b:
            return f"{i} {a} {b}"
    raise AssertionError()


def expected(want, a, b):
    mask = int(want == a) + 2*int(want == b)
    return f"{mask}\n{difference(want,a)}\n{difference(want,b)}\n".encode()


def cases():
    yield from product((b"", b"\x00", b"\xff", b"\x00\xff"), repeat=3)
    rng = random.Random(31241)
    for n in (1, 2, 16, 17, 18, 4095, 4096, 4097, 8191, 8192, 8193, 65537):
        raw = rng.randbytes(n)
        for k in sorted({0, n//2, n-1}):
            other = raw[:k] + bytes([255-raw[k]]) + raw[k+1:]
            yield raw, raw, other
            yield raw, other, raw[:k]
        yield raw, raw+b"\x00", raw
        yield raw, raw[:-1], raw+b"\xff"
        yield raw, raw, raw
    for _ in range(32):
        raw = rng.randbytes(rng.randrange(8195))
        yield tuple(raw[:rng.randrange(len(raw)+1)] + rng.randbytes(rng.randrange(9))
                    for _ in range(3))


def emit(cli, owner, root):
    src = (LAB / "library/decimal.nova").read_bytes() + (ROOT / "compare.nova").read_bytes()
    path = root/"combined.nova"
    path.write_bytes(src)
    args = [cli, "--library", path]
    assert not run([*args, "--check"])
    signatures = {k: v["signature"] for k, v in json.loads(run([*args, "--inspect"])).items()}
    assert signatures["start"] == "() -> State" and "main" not in signatures
    assert signatures["compare"] == "(State, &Array<usize>, &Array<usize>, &Array<usize>) -> State"
    assert signatures["finish"] == "(State, &mut Array<usize>) -> void"
    assert not run([owner/"check"], input=src)
    host = (ROOT / "files.h").read_bytes()
    yield "A3", run([*args, "--emit-c"]) + host
    yield "B4", run(["bash", owner/"c11.sh"], input=src) + host


def result(exe, args, code=0, stdout=b"", stderr=b"", sink=sp.PIPE):
    p = sp.run([exe, *args], env=ENV, stdin=sp.DEVNULL, timeout=30, stdout=sink, stderr=sp.PIPE)
    assert (p.returncode, p.stdout, p.stderr) == (code, stdout, stderr), (
        code, stdout, stderr, p.returncode, p.stdout, p.stderr[:300])


def test(exe, paths, samples):
    counts = Counter()
    for inputs in samples:
        for path, data in zip(paths, inputs, strict=True):
            path.write_bytes(data)
        output = expected(*inputs)
        assert len(output) <= 80
        result(exe, paths, stdout=output)
        counts[output[:1].decode()] += 1
        assert all(p.read_bytes() == d for p, d in zip(paths, inputs, strict=True))
    return counts


def errors(exe, paths):
    a, b, c = paths
    result(exe, [], 1, stderr=b"example: expected three paths\n")
    result(exe, [a, b, a.parent/"missing"], 1, stderr=b"example: open\n")
    for i in range(3):
        wrong = list(paths)
        wrong[i] = a.parent
        result(exe, wrong, 1, stderr=b"example: read\n")
    result(exe, [b, b, b], stdout=b"3\n-\n-\n")
    with open("/dev/full", "wb") as f:
        result(exe, paths, 1, None, b"example: write\n", f)
    return 7


def limits(exe, code, paths, cc, san):
    for p in paths:
        p.write_bytes(b"")
    for n in (0, 5, 6):
        build(exe, code, cc, san, [f"-DNOVA_STACK_BYTES={n*8}"])
        if n == 0:
            result(exe, paths, 1, stderr=b"example: empty stack\n")
        if n == 5:
            result(exe, paths, -signal.SIGABRT, stderr=b"78:5: Nova trap: stack capacity\n")
        if n == 6:
            result(exe, paths, stdout=b"3\n-\n-\n")
    mark = b"S_State state = fn_start();"
    assert code.count(mark) == 1
    modified = code.replace(mark, mark + b" state.f_offset = SIZE_MAX;")
    build(exe, modified, cc, san)
    paths[1].write_bytes(b"\x01")
    paths[2].write_bytes(b"\xff")
    result(exe, paths, stdout=b"0\n18446744073709551615 256 1\n18446744073709551615 256 255\n")
    for p in paths:
        p.write_bytes(b"a")
    result(exe, paths, -signal.SIGABRT, stderr=b"64:21: Nova trap: overflow\n")
    return 5


def evidence(root, stream):
    programs = []
    frozen = [json.loads(x) for x in (LAB/"intent/checked.jsonl").read_text().splitlines()]
    for task in "DT":
        src = goal(task)
        exe = root/task
        c = run([stream, "--emit-c", "-"], input=src)
        [r] = [x for x in frozen[1:] if x["task"] == task]
        assert digest(src) == r["module"] and digest(c) == r["checks"][0][-1]
        build(exe, c, "gcc", False)
        programs.append(exe)
    for data in [*hidden(), *(d for _, d in variants())]:
        a, b = [sp.run([exe], capture_output=True, timeout=30, check=True, input=data)
                for exe in programs]
        assert not a.stderr and not b.stderr
        assert a.stdout == answer("D", data) and b.stdout == answer("T", data)
        for task in "DT":
            yield answer(task, data), a.stdout, b.stdout


def exercise(cli, owner, stream, root):
    exe = root / "example"
    paths = tuple(root / name for name in ("want", "a", "b"))
    records = list(evidence(root, stream))
    assert len(records) == 716
    for name, code in emit(cli, owner, root):
        for cc in ("gcc", "clang"):
            for san in (False, True):
                build(exe, code, cc, san)
                samples = test(exe, paths, cases())
                assert set(samples) == set("0123")
                failures = errors(exe, paths)
                large = [(d, d, d[:-1]) for _, d in variants()]
                assert test(exe, paths, large) == {"1": 2}
                actual = {}
                if cc == "gcc" and not san:
                    actual = test(exe, paths, records)
                    assert actual == {"1": 356, "2": 356, "3": 4}
                n = limits(exe, code, paths, cc, san)
                print(json.dumps(dict(tool=name, c11=digest(code), cc=cc, san=san, cases=samples,
                                      failures=failures, limits=n, large=len(large), a13=actual),
                                 sort_keys=True), flush=True)
        for block in (1, 17):
            build(exe, code, "gcc", False, [f"-DEXAMPLE_BLOCK={block}"])
            counts = test(exe, paths, cases())
            assert counts == samples
            print(json.dumps(dict(tool=name, block=block, cases=counts), sort_keys=True), flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 4:
        raise SystemExit("python3 -BS example.py NOVA OWNER NOVA_STREAM")
    with TemporaryDirectory() as work:
        exercise(*(Path(p).absolute() for p in sys.argv[1:]), Path(work))
