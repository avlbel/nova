"""A15. Reuse A14 transport and A13 observations with nominal record fields."""
from pathlib import Path
import json
import signal
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parent
sys.path.insert(0, str(LAB / "example"))
from example import build, cases, digest, errors, evidence, result, run, test, variants


def source(folder):
    return (LAB / "library/decimal.nova").read_bytes() + (folder / "compare.nova").read_bytes()


def bounds(exe, code, paths, cc, san):
    for p in paths:
        p.write_bytes(b"")
    for n in (0, 5, 6):
        build(exe, code, cc, san, [f"-DNOVA_STACK_BYTES={n*8}"])
        if n == 0:
            result(exe, paths, 1, stderr=b"example: empty stack\n")
        if n == 5:
            result(exe, paths, -signal.SIGABRT, stderr=b"67:5: Nova trap: stack capacity\n")
        if n == 6:
            result(exe, paths, stdout=b"3\n-\n-\n")
    mark = b"S_State state = fn_start();"
    assert code.count(mark) == 1
    build(exe, code.replace(mark, mark+b" state.f_offset = SIZE_MAX;"), cc, san)
    paths[1].write_bytes(b"\x01")
    paths[2].write_bytes(b"\xff")
    result(exe, paths, stdout=b"0\n18446744073709551615 256 1\n18446744073709551615 256 255\n")
    for p in paths:
        p.write_bytes(b"a")
    result(exe, paths, -signal.SIGABRT, stderr=b"54:28: Nova trap: overflow\n")
    return 5


def generated(cli, kits, root, src):
    path = root / "input.nova"
    path.write_bytes(src)
    args = [cli, "--library", path]
    assert not run([*args, "--check"])
    signatures = {k: v["signature"] for k, v in json.loads(run([*args, "--inspect"])).items()}
    assert signatures["start"] == "() -> State" and "main" not in signatures
    assert signatures["compare"] == "(State, &Array<usize>, &Array<usize>, &Array<usize>) -> State"
    assert signatures["finish"] == "(State, &mut Array<usize>) -> void"
    host = (LAB / "example/files.h").read_bytes()
    codes = []
    for kit in kits:
        assert not run([kit/"check"], input=src)
        codes.append(run(["bash", kit/"c11.sh", "--diagnostics=json"], input=src))
    assert len(codes) == 2 and codes[0] == codes[1]
    yield "A3", run([*args, "--emit-c"]) + host
    yield "candidate", codes[0] + host


def exercise(cli, stream, kits, root, src=None):
    exe = root / "probe"
    paths = tuple(root / name for name in ("want", "a", "b"))
    records = list(evidence(root, stream))
    assert len(records) == 716
    samples = list(cases())
    large = [(d, d, d[:-1]) for _, d in variants()]
    for name, code in generated(cli, kits, root, source(ROOT) if src is None else src):
        for cc in ("gcc", "clang"):
            for san in (False, True):
                build(exe, code, cc, san)
                counts = test(exe, paths, samples)
                assert counts == {"0": 113, "1": 45, "2": 24, "3": 16}
                failures = errors(exe, paths)
                assert test(exe, paths, large) == {"1": 2}
                actual = {}
                if cc == "gcc" and not san:
                    actual = test(exe, paths, records)
                    assert actual == {"1": 356, "2": 356, "3": 4}
                n = bounds(exe, code, paths, cc, san)
                print(json.dumps(dict(tool=name, c11=digest(code), cc=cc, san=san, cases=counts,
                                      failures=failures, limits=n, large=len(large), a13=actual),
                                 sort_keys=True), flush=True)
        for block in (1, 17):
            build(exe, code, "gcc", False, [f"-DEXAMPLE_BLOCK={block}"])
            assert test(exe, paths, samples) == counts
            print(json.dumps(dict(tool=name, block=block, cases=counts), sort_keys=True), flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 5:
        raise SystemExit("python3 -BS exercise.py NOVA NOVA_STREAM A15_GCC A15_CLANG")
    cli, stream, *kits = (Path(p).absolute() for p in sys.argv[1:])
    with TemporaryDirectory() as work:
        exercise(cli, stream, kits, Path(work))
