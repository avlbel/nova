"""A12. Enumerate admission, failure order, capacity and byte controls."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from generate import Compiler, Error, generate, stream01
from preflight import ALPHA, MODES, build
from verify import exercise, expect

WC = (ALPHA / "wc.nova").read_text()
CRLF = (ALPHA / "crlf.nova").read_text()
FAULT = (ALPHA / "fault.nova").read_text()
# Keep the byte and column of the failing index in the A1 test.
INDEX = FAULT.replace("out.push(data[data.len])", "let x =  data[data.len]\n        out.push(x)")


def fallback():
    yield "fault", FAULT, "use"
    yield "unused", WC.replace("let c = data[i]", "let c: usize = 0"), "unused"
    yield "called", WC + """
fn extra(s: State, b: &Array<usize>, sink: &mut Array<usize>) -> State {
    return feed(s, b, &mut sink)
}
""", "called"
    for label, statement in (
        ("array", "let old = data"),
        ("loan", "let old = &data"),
        ("element", "let old = &data[i]"),
        ("pass", "observe(data)"),
        ("reborrow", "observe(&data)"),
        ("dead", "if false { observe(data) }"),
        ("sum", "let x = data[i] + 1"),
        ("index", "let x = data[data[i]]"),
        ("push", "out.push(data[i])"),
        ("var", "var tmp = data[i]"),
        ("nested", "let old = Pair { item: data[i] }"),
    ):
        prefix = "struct Pair { item: usize }\nfn observe(chunk: &Array<usize>) {}\n"
        src = prefix + WC.replace("let c = data[i]", statement + "\n        let c = data[i]")
        yield label, src, "use"


def regular(src):
    compiler = Compiler(src)
    unit = compiler.build(library=True)
    stream01.validate(compiler.program)
    return stream01.executable(unit).encode()


def controls():
    for label, src, expected in fallback():
        plain = regular(src)
        assert generate(src, "plain") == ("plain", plain)
        assert generate(src, "bytes") == (expected, plain), label
        yield [label, expected]
    for label, src in (
        ("renamed", WC.replace("data", "window")),
        ("same-field", WC.replace("lines", "data")),
        ("constant", INDEX),
        ("typed", CRLF.replace("let c =", "let c: usize =")),
    ):
        assert generate(src, "plain")[1] == regular(src)
        status, code = generate(src, "bytes")
        assert status == "bytes" and code.count(b"NStreamInput") == 4, label
        yield [label, status]
    for label, src in (
        ("syntax", WC + "fn extra("),
        ("signature", WC.replace("data: &Array", "data: &mut Array")),
        ("type", WC.replace("let c =", "let c: bool =")),
        ("bad-use", WC.replace("let c =", "data.push(0)\n        let c =")),
        ("competing", WC.replace("let c =", "let c: bool =").replace("fn feed", "fn read")),
    ):
        errors = []
        for method in (regular, lambda src: generate(src, "plain"), lambda src: generate(src, "bytes")):
            try:
                method(src)
            except Error as e:
                errors.append([e.code, str(e)])
        assert len(errors) == 3 and errors[0] == errors[1] == errors[2], (label, errors)
        yield [label, errors[0]]


def boundaries():
    for label, src, name in (("normal", FAULT, "fault"), ("indexed", INDEX, "fault"),
                             ("W", WC, "wc"), ("R", CRLF, "crlf")):
        for mode in MODES:
            status, code = generate(src, mode)
            assert status == (mode if label != "normal" or mode == "plain" else "use")
            rows = list(exercise(name, mode, code))
            assert len(rows) == 12
            zero = 0
            if label == "W":
                for cc in ("gcc", "clang"):
                    for san in (True, False):
                        with TemporaryDirectory() as work:
                            exe = Path(work) / "empty"
                            build(exe, code, cc, san, ["-DNOVA_STACK_BYTES=7"])
                            for data in (b"", b"x"):
                                expect(exe, data, b"", 1, b"Nova stream: empty stack\n")
                                zero += 1
            yield dict(label=label, mode=mode, action=status, builds=len(rows),
                       cases=sum(r["cases"] for r in rows), empty=zero)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 1:
        raise SystemExit("python3 -BS edges.py")
    print(json.dumps(dict(controls=list(controls())), sort_keys=True), flush=True)
    for row in boundaries():
        print(json.dumps(row, sort_keys=True), flush=True)
