"""Differential checks of a standalone B4 generator. No source-specific lowering."""

from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import subprocess as sp
import tempfile

import names_check
import scalar_check
import scalar_scope
import verify as v

MASK = 2**64 - 1
PREAMBLE = (v.HERE / "emit_runtime.h").read_text()
OPS = ("||", "&&", "==", "!=", "<", ">", "<=", ">=", "+", "-", "*", "/", "%")
WORDS = ("var", "let", "while", "loop", "if", "return", "break", "continue")
SPECIAL = ["", " ", "\0", "==\0", "\t", "\n", '"', "\\", "🙂", "\u2028", "??/", "Ж"]
BOUND = [
    0,
    1,
    9,
    10,
    13,
    31,
    32,
    63,
    64,
    127,
    128,
    255,
    256,
    2047,
    2048,
    65535,
    65536,
    2**32,
    MASK,
]


def program():
    return (
        scalar_check.program()
        + (v.HERE / "emit.nova").read_text()
        + (v.HERE / "arithmetic.nova").read_text()
    )


def library():
    return "\n".join(f for _, f in scalar_scope.extract(scalar_check.program()))


def compile_source(exe, src, ok=True, cap=None):
    raw = src if isinstance(src, bytes) else src.encode()
    args = [exe] if cap is None else [exe, str(cap)]
    r = sp.run(args, input=raw, capture_output=True, timeout=30)
    assert r.returncode == (0 if ok else 2) and not r.stderr and bool(r.stdout) == ok, (
        args,
        raw[:128],
        r.returncode,
        r.stdout[:64],
        r.stderr[:300],
    )
    return r.stdout.decode("ascii")


PUSH_INPUT = 131072


def edge_cases(calls=False, views=False, readers=False, push=False):
    def nested(n):
        return (
            "fn n(x:bool)->usize{" + "if x{" * n + "return 0" + "}" * n + "\nreturn 1}"
        )

    def prefix(n):
        return "fn n(x:bool)->bool{return " + "!" * n + "x}"

    def string(n):
        return 'fn n(x:String)->bool{return x=="' + "z" * n + '"}'

    def params(n):
        return (
            "fn n(" + ",".join(f"v{i}:usize" for i in range(n)) + ")->usize{return v0}"
        )

    def name(n):
        return "fn " + "z" * n + "()->bool{return true}"

    for func, n in [
        (nested, 64),
        (prefix, 255 if calls else 64),
        (string, 1024),
        (params, 64),
        (name, 48),
    ]:
        yield func(n), True
        yield func(n + 1), False
    valid = "fn yes()->usize{return 1}"
    limit = PUSH_INPUT if push else 65536
    yield valid.ljust(limit), True
    yield valid.ljust(limit + 1), False
    for s in (
        "",
        "fn",
        "struct T{x:i32}",
        "fn f(){}",
        "fn f(x:&Array<usize>)->usize{return 0}",
        "fn f(x:usize)->usize{return x+1}",
        "fn f()->i32{return -1}",
        "fn f(x:String)->usize{return x.len}",
        "fn f()->i32{return f()}",
        "fn f()->bool{return true\nreturn false}",
        "fn f()->bool{return x}",
        "fn f()->usize{return 18446744073709551616}",
        "fn f()->usize{return true}",
        "fn f()->bool{var b=true\nb=false\nreturn b}",
        "fn f()->bool{while true {return true}\nreturn false}",
        'fn f()->bool{return "\\ud800" == "x"}',
        "fn f()->usize{if true{return 1}}",
        "fn f()->bool{let y=y\nreturn y}",
        "fn f()->bool{return false && x}",
        "fn f(x:bool)->bool{let x=false\nreturn x}",
    ):
        ok = calls and s in (
            "fn f(x:usize)->usize{return x+1}",
            "fn f()->i32{return -1}",
            "fn f()->bool{var b=true\nb=false\nreturn b}",
            "fn f()->bool{while true {return true}\nreturn false}",
        )
        if push and s == "fn f(){}":
            ok = True
        if views and s == "fn f(x:String)->usize{return x.len}":
            ok = True
        if readers and s == "fn f(x:&Array<usize>)->usize{return 0}":
            ok = True
        yield s, ok
        if s:
            yield valid + "\n" + s, ok
    for raw in (
        b"\x80",
        b"\xf0",
        b"\xe0\x80\x80",
        b"\xc1\x81",
        b"\xed\xa0\x80",
        b"\xf4\x90\x80\x80",
        b"\xf5",
    ):
        yield valid.encode() + b"//" + raw, False


def reject(runners, records=False, calls=False, views=False, readers=False, push=False):
    cases = list(edge_cases(calls, views, readers, push))
    for exe in runners.values():
        for src, ok in cases:
            compile_source(
                exe,
                src,
                ok
                or (
                    records
                    and src
                    in ("struct T{x:i32}", "fn yes()->usize{return 1}\nstruct T{x:i32}")
                ),
            )
        src = library()
        expected = compile_source(exe, src)
        assert compile_source(exe, src, cap=len(expected)) == expected
        for n in (0, 1, 7, 23, len(expected) // 2, len(expected) - 1):
            compile_source(exe, src, False, n)
    print("edges", len(cases), "limits", 7, flush=True)


def c_string(word):
    raw = word.encode()
    return (
        '(NString){(const uint8_t *)"'
        + "".join(f"\\{b:03o}" for b in raw)
        + '",'
        + str(len(raw))
        + "}"
    )


def own():
    """Compare every pair of bytes, plus string and usize boundaries."""
    main = [
        "for (size_t a=0;a<256;a++) {",
        "assert(fn_newline(a)==(a==10||a==13));",
        "assert(fn_letter(a)==(a==95||(a>=65&&a<=90)||(a>=97&&a<=122)));",
        "assert(fn_digit(a)==(a>=48&&a<=57));",
        "for(size_t b=0;b<256;b++) assert(fn_paired(a,b)==((b==61&&(a==61||a==33||a==60||a==62))||(a==45&&b==62)||(a==b&&(a==38||a==124))));}",
    ]
    for x in BOUND:
        main.append(
            f"assert(fn_utf8_width({x}ULL)=={1 + (x >= 128) + (x >= 2048) + (x >= 65536)});"
        )
    generic = ["Array", "Pool", "Store", "Link"]
    basic = ["bool", "usize", "i32", "String"]
    for w in [*OPS, *WORDS, *SPECIAL, *generic, *basic]:
        c = c_string(w)
        prec = (1, 2, 3, 3, 4, 4, 4, 4, 5, 5, 6, 6, 6)[OPS.index(w)] if w in OPS else 0
        stmt = WORDS.index(w) + 1 if w in WORDS else 9
        main.extend(
            [
                f"assert(fn_{name}({c})=={value});"
                for name, value in [
                    ("generic", int(w in generic)),
                    ("basic", int(w in basic)),
                    ("precedence", prec),
                    ("statement_kind", stmt),
                ]
            ]
        )
    return library(), main


def cases(count, seed, rows):
    rng = random.Random(seed)
    choose = rng.choice
    cmp_ops = {
        "==": int.__eq__,
        "!=": int.__ne__,
        "<": int.__lt__,
        ">": int.__gt__,
        ">=": int.__ge__,
        "<=": int.__le__,
    }

    def tree(depth):
        if depth and rng.randrange(4):
            a, x = tree(depth - 1)
            if rng.randrange(5) == 0:
                return f"!({a})", lambda v: not x(v)
            b, y = tree(depth - 1)
            op = choose(("&&", "||", "==", "!="))
            return f"({a} {op} {b})", lambda v: {
                "&&": x(v) and y(v),
                "||": x(v) or y(v),
                "==": x(v) == y(v),
                "!=": x(v) != y(v),
            }[op]
        k = rng.randrange(5)
        if k == 0:
            s = choose(SPECIAL + list(WORDS))
            equal = bool(rng.randrange(2))
            return f"(s {'==' if equal else '!='} {json.dumps(s)})", lambda v: (
                v[3] == s
            ) == equal
        if k == 1:
            return "flag", lambda v: v[2]
        op = choose(list(cmp_ops))
        value = choose(BOUND) if k == 2 else None
        if k == 4:
            return f"(i {op} 0)", lambda v: cmp_ops[op](v[4], 0)
        return f"(x {op} {value if value is not None else 'y'})", lambda v: cmp_ops[op](
            v[0], value if value is not None else v[1]
        )

    for start in range(0, count, 32):
        docs = []
        main = []
        for i in range(start, min(start + 32, count)):
            a, f = tree(rng.randrange(5))
            b, g = tree(rng.randrange(5))
            docs.append(f"""fn p{i}(x:usize,y:usize,flag:bool,s:String,i:i32)->usize{{
let a={a}
var b:bool={b}
if a {{
    if !b {{ let z=x
        return z }}
    return ٧
}} else {{
    if b {{ return y }} else {{ let z:usize=18446744073709551615
        return z }}
}}
}}""")
            for j in range(rows):
                x, y = choose(BOUND), choose(BOUND)
                z = choose([-(2**31), -1, 0, 1, 2**31 - 1])
                flag = bool(rng.randrange(2))
                s = choose(SPECIAL + list(WORDS))
                v = (x, y, flag, s, z)
                answer = (7 if g(v) else x) if f(v) else (y if g(v) else MASK)
                main.append(
                    f"assert(fn_p{i}({x}ULL,{y}ULL,{int(flag)},{c_string(s)},{z})=={answer}ULL);"
                )
        yield "\n".join(docs), main


def conditions():
    src = """fn compare(x:usize,b:bool,s:String)->usize{
    if x==1 {return 1}
    if s=="yes" {return 2}
    if !b {return 3}
    if b && s!="no" {return 4}
    if b {return 5}
    return 0
}"""
    tests = [
        (1, 0, "yes", 1),
        (0, 0, "yes", 2),
        (0, 0, "no", 3),
        (0, 1, "", 4),
        (0, 1, "no", 5),
    ]
    return src, [
        f"assert(fn_compare({x},{b},{c_string(s)})=={answer});"
        for x, b, s, answer in tests
    ]


def run_c(folder, cc, code, main, san):
    flags = v.FLAGS.copy()
    if san:
        flags.extend([*v.SAN, "-no-pie"])
        if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
            flags.extend(["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]])
    if cc == "clang":
        flags.append("-Werror=parentheses-equality")
    src = folder / "run.c"
    src.write_text(
        code + "\n#include <assert.h>\nint main(void){\n" + "\n".join(main) + "\n}\n"
    )
    exe = folder / "run"
    proc = sp.run(
        [cc, *flags, src, "-o", exe],
        capture_output=True,
        timeout=120,
    )
    assert not proc.returncode, proc.stderr[:500]
    p = sp.run([exe], capture_output=True, timeout=30)
    assert not p.returncode and not p.stderr and not p.stdout, p.stderr[:500]


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--random", type=int, default=128)
    opt.add_argument("--seed", type=int, default=3001)
    opt.add_argument("--sanitize", action="store_true")
    opt.add_argument("--smoke", action="store_true")
    opt.add_argument("--rows", type=int, default=32)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        runners = names_check.build(
            root, args.smoke, args.sanitize, program, "emit_driver.c"
        )
        reject(runners)
        example, tests = conditions()
        for exe in runners.values():
            unit = compile_source(exe, example)
            assert "if((v" not in unit
        run_c(
            root, "cc" if args.smoke else "clang", PREAMBLE + unit, tests, args.sanitize
        )
        print("conditions ok", flush=True)
        digest = sha256()
        for i, (src, checks) in enumerate(
            [own(), *cases(5 if args.smoke else args.random, args.seed, args.rows)]
        ):
            versions = {compile_source(exe, src) for exe in runners.values()}
            assert len(versions) == 1
            (output,) = versions
            ref = v.check(src)
            for cc in ("cc",) if args.smoke else ("gcc", "clang"):
                for code in (ref, PREAMBLE + output):
                    run_c(root, cc, code, checks, args.sanitize)
            for data in (src, output, *checks):
                digest.update(data.encode())
            if i == 0:
                print(
                    "own",
                    len(src),
                    len(output),
                    sha256(output.encode()).hexdigest(),
                    flush=True,
                )
            print("batch", i, len(checks), digest.hexdigest(), flush=True)


if __name__ == "__main__":
    main()
