"""Independent acceptance check. Compile no executable from mutated input."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import tempfile

import emit_check
import emit_host
import verify as v


def inputs():
    yield emit_check.conditions()[0]
    yield """struct Pair{key:usize\nok:bool}
fn choose(p:Pair,s:String)->Pair{
    let b=p.ok && s!="x"
    if b || p.key==0 {
        return Pair{ok:s=="?",key:p.key}
    } else {
        return Pair{key:18446744073709551615,ok:!p.ok}
    }
}"""
    yield """fn f(a:bool,b:bool,x:i32,y:i32,s:String)->i32{
    if a==b {
        if (x==y) && (s=="\\u0000") {return x}
        if !(a || b) {return 1}
    }
    if "🙂"==s {return 3}
    return y
}"""
    yield """fn z(x:i32, t:Box)->Box{
    let a=Box{i:0,b:t.i==x}
    if a.b {return a}
    return t
}
struct Box{i:i32\nb:bool}"""


def edits():
    for source in inputs():
        data = source.encode()
        yield data
        for i in range(len(data)):
            yield data[:i] + data[i + 1 :]
            yield data[:i] + b"(" + data[i:]
            yield data[:i] + b")" + data[i:]
            yield data[:i] + b"\xff" + data[i + 1 :]
        for first, end, *_ in v.oracle(source):
            if first == end:
                continue
            for other in (
                b"==",
                b"!",
                b"0",
                b"true",
                b"x",
                b"&&",
                b'"a"',
                b"{}",
                b"let",
                b"\n",
            ):
                yield data[:first] + other + data[end:]


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        emit_host.cycle(root, "clang", records=True)
        counts = Counter()
        digest = sha256()
        for src in dict.fromkeys(edits()):
            p = sp.run([root / "emit"], input=src, capture_output=True, timeout=10)
            assert not p.stderr and p.returncode in (0, 2), (
                src,
                p.returncode,
                p.stderr[:240],
            )
            digest.update(len(src).to_bytes(8, "little"))
            digest.update(src)
            digest.update(len(p.stdout).to_bytes(8, "little"))
            digest.update(p.stdout)
            if p.returncode:
                assert not p.stdout
                counts["declined"] += 1
                continue
            assert p.stdout
            v.check(src.decode())
            c = emit_check.PREAMBLE.encode() + p.stdout
            result = sp.run(
                [
                    "clang",
                    "-std=c11",
                    "-pedantic-errors",
                    "-Werror=parentheses-equality",
                    "-fsyntax-only",
                    "-x",
                    "c",
                    "-",
                ],
                input=c,
                capture_output=True,
                timeout=10,
            )
            assert not result.returncode, (src, p.stdout[:240], result.stderr[:400])
            counts["checked"] += 1
        assert min(counts["checked"], counts["declined"]) > 0
        print(dict(counts), digest.hexdigest())


if __name__ == "__main__":
    main()
