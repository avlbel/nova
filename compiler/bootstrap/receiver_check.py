"""String receivers in one B4 --with-series kit. No C compilation or timings."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess as sp
from tempfile import TemporaryDirectory

from subset import Error, Outside, check


# A single @ marks the first full-language type error. The B4 outcome is
# independent: a malformed subtree inside an unsupported call can be skipped.
def cases():
    prefix = "// Ж🙂\nfn f(s:String,lo:usize,hi:usize)->usize{\n"

    def expr(text, why="ok", *, setup="", outside=False):
        return prefix + setup + "return " + text + "}\n", why, outside

    # Variables of type String, including names bound to temporaries.
    for setup, obj in (
        ("", "s"),
        ("", "((s))"),
        ("let t=s\n", "t"),
        ('var t:String="xy"\n', "(t)"),
        ("let t=s.slice_bytes(lo,hi)\n", "t"),
        ("let t:String=s.slice_bytes(0,s.byte_len)\n", "(t)"),
    ):
        for suffix in (".byte(0)", ".slice_bytes(lo,hi).byte_len", ".len", ".byte_len"):
            yield expr(obj + suffix, setup=setup)
    for value in ("(s.byte)(lo)", "(s.slice_bytes)(lo,hi).len",
                  "s.byte(s.slice_bytes(lo,hi).len)", "s.slice_bytes(s.byte(lo),hi).len",
                  "(s.slice_bytes(0,1)).byte_len", "s.slice_bytes(lo,hi).len"):
        yield expr(value)

    # Root method calls on a temporary must be refused even if the bounds
    # already have known types. Calls on literals are outside this profile too.
    for bounds in ("lo,hi", "0,1", "@true,hi", "lo,@false", "@true,false"):
        view = "s.slice_bytes(" + bounds + ")"
        for text in (view + ".byte(0)", "(" + view + ").byte(hi)",
                     view + ".slice_bytes(0,1).byte_len", "(" + view + ".slice_bytes)(lo,hi).len"):
            yield expr(text, "body")
    for value in ("s.slice_bytes(lo,hi).byte(@true)",
                  "s.slice_bytes(@true,hi).byte(false)",
                  "s.slice_bytes(@false,hi).slice_bytes(true,hi).len",
                  "s.byte(s.slice_bytes(lo,hi).byte(0))",
                  '("ab").byte(0)', '"ab".slice_bytes(0,1).len'):
        yield expr(value, "body")

    # Direct calls must still visit both bounds in order. A type failure
    # before the first unsupported chain must keep its own diagnostic.
    for text in ("s.byte(@true)", "s.slice_bytes(@true,false).len",
                 "s.slice_bytes(lo,@false).byte_len", "s.byte(@true)+s.byte(false)",
                 "s.slice_bytes(@true,hi).len+s.slice_bytes(lo,hi).byte(false)"):
        yield expr(text, "type_mismatch")
    yield expr("s.byte(@missing)", "unknown_variable")
    yield expr("s.slice_bytes(@absent,false).len", "unknown_variable")
    yield expr("@s.slice_bytes(lo,hi).other", "string_field")
    for text in ("@s.byte()", "@s.byte(lo,hi)", "@s.slice_bytes(0).len", "@s.other(lo)"):
        yield expr(text, "body")

    # Full Nova also accepts these. The B0 filter already excludes them.
    yield expr("s.slice(lo,hi).byte(0)", "body", outside=True)
    yield "fn g(s:String)->String{return s}\n" + prefix + "return g(s).byte(0)}", "signature", True
    yield "fn f(a:&Array<String>)->usize{return a[0].byte(0)}", "signature", True


def position(src, at):
    return f"{src.count(chr(10), 0, at) + 1}:{at - src.rfind(chr(10), 0, at)}"


def expected(marked, why, outside):
    assert marked.count("@") <= 1
    at = marked.find("@")
    src = marked.replace("@", "")
    try:
        # check first runs the full Compiler.build(library=True).
        check(src)
    except Error as err:
        assert at >= 0 and not outside and (err.code, err.pos) == ("E_TYPE", position(src, at)), (
            src, err.code, err.pos)
    except Outside:
        assert at < 0 and outside, src
    else:
        assert at < 0 and not outside, src
    if why == "ok":
        assert at < 0 and not outside
        return src.encode(), b""
    if why in ("body", "signature"):
        code = "B4_PROFILE"
        at = src.index("fn ") + 3
    else:
        code = "B4_CHECK"
        assert at >= 0
    start = len(src[:at].encode())
    length = len(re.match(r"[a-z]+", src[at:])[0])
    diagnostic = dict(code=code, reason=why, pos=position(src, at), span=[start, start + length])
    return src.encode(), json.dumps(diagnostic, separators=(",", ":")).encode() + b"\n"


def audit(kit, root):
    rows = list(cases())
    seen = set()
    counts = Counter()
    failures = Counter()
    digest = sha256()
    paths = []
    replies = []
    for i, row in enumerate(rows):
        raw, error = expected(*row)
        assert raw not in seen
        seen.add(raw)
        path = root / f"{i}.nova"
        path.write_bytes(raw)
        paths.append(path)
        replies.append(error or b"0\n")
        counts[row[1]] += 1
        for name, args in (("check", []), ("emit", ["--diagnostics=json", "4194560"])):
            p = sp.run([kit / name, *args], input=raw, capture_output=True, timeout=10)
            valid = (p.returncode, p.stderr) == (2 if error else 0, error)
            valid &= (not p.stdout if name == "check" or error else b"fn_f(" in p.stdout)
            if not valid:
                if not failures[name]:
                    print(name, i, raw.decode().strip(), "expected", error, "got", p.returncode,
                          p.stderr, p.stdout[:300])
                failures[name] += 1
            if name == "emit":
                for part in raw, p.stdout, p.stderr:
                    digest.update(sha256(part).digest())

    for begin in range(0, len(rows), 16):
        batch = paths[begin:begin + 16]
        p = sp.run([kit / "check-series", *batch], input=b"", capture_output=True, timeout=10)
        lines = p.stdout.splitlines(keepends=True)
        assert (p.returncode, p.stderr, len(lines)) == (0, b"", len(batch))
        for i, line in enumerate(lines, begin):
            if line != replies[i]:
                if not failures["series"]:
                    print("series", i, "expected", replies[i], "got", line)
                failures["series"] += 1
    print(len(rows), dict(counts), "outside B0", sum(row[2] for row in rows),
          "E_TYPE", sum("@" in row[0] for row in rows))
    print("C and diagnostics", digest.hexdigest())
    assert not failures, dict(failures)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    parser = ArgumentParser()
    parser.add_argument("kit", type=Path)
    with TemporaryDirectory() as work:
        audit(parser.parse_args().kit.resolve(strict=True), Path(work))
