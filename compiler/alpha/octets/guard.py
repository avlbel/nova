"""Additional A12 scope checks. No change to the original sample or timings."""
from tempfile import TemporaryDirectory
from pathlib import Path

from edges import WC, generate, regular
from preflight import MODES, build, data, hashes, trial


def cases():
    for label, args, statement, expected in (
        ("field", "", "let n = &data.len", "use"),
        ("argument", "n: &usize", "data(&data.len)", "use"),
        ("array", "xs: &Array<usize>", "data(data)", "use"),
        ("call", "", "data()", "bytes"),
        ("length", "n: usize", "data(data.len)", "bytes"),
    ):
        src = f"fn data({args}) {{}}\n" + WC.replace("let c =", statement + "\n        let c =")
        yield label, src, expected


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    assert len(hashes()) == 36
    examples = list(data("W", True))
    for label, src, expected in cases():
        for mode in MODES:
            status, code = generate(src, mode)
            assert status == ("plain" if mode == "plain" else expected)
            assert (code == regular(src)) == (status != "bytes")
            with TemporaryDirectory() as work:
                exe = Path(work) / "probe"
                for cc in ("gcc", "clang"):
                    for san in (False, True):
                        build(exe, code, cc, san)
                        n = trial(exe, examples, all_inputs=not san)
                        assert n == (112 if san else 358), (label, mode, cc, san, n)
                        print(label, mode, status, cc, int(san), n, flush=True)
