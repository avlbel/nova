"""Source-level controls. A different target, unsafe RHS or contract must not match."""
from candidate import Candidate, Compiler, Error, MODES


def loop(body, counter="var n: usize = 0", result="usize", prefix=""):
    return prefix + f"""fn total(ok: bool, a: &Array<usize>) -> {result} {{
    {counter}
    loop {{
        {body}
        break
    }}
    return n
}}
"""


POSITIVE = (
    (loop("if ok { n = n + 1 }"), 1, 0),
    (loop("if !ok || (n > 1 && n <= 20) { n = n + 1 }"), 1, 2),
    (loop("if ok { n = n + 1 }\nif !ok { n = n + 1 }"), 2, 0),
    (loop("if ok && false { n = n + 1 } else { n = 0 }"), 0, 1),
)
NEGATIVE = (
    loop("if ok { n = n + 1 }", "var n: i32 = 0", "i32"),
    loop("if ok { n = n + 1 }", "var n: int[0..1] = 0"),
    loop("if ok { n = n + 2 }"),
    loop("if ok { n = 1 + n }"),
    loop("if ok { n = n - 1 }"),
    loop("if ok { n = n + 1 } else { n = 1 }"),
    loop("if ok { n = n + 1\nn = n + 1 }"),
    loop("if ok { n = n + 1\nbreak }"),
    loop("let z = n\nif ok { n = z + 1 }"),
    loop("let ref = &n\nif ok { n = n + 1 }"),
    loop("if ok && a[0] == 1 { n = n + 1 }"),
    loop("if ok || 1 / n > 0 { n = n + 1 }"),
    loop("if ok && n + 1 > 0 { n = n + 1 }"),
    loop("if ok || a.len > 0 { n = n + 1 }"),
    loop("if ok && f(n) { n = n + 1 }",
         prefix="fn f(x: usize) -> bool { return x == 0 }\n"),
    """struct Meter { n: usize }
fn add(s: &mut Meter, a: bool) {
    loop {
        if a { s.n = s.n + 1 }
        break
    }
}
""",
    """fn inc(s: &mut Array<usize>, a: bool) {
    loop {
        if a { s[0] = s[0] + 1 }
        break
    }
}
""",
    "fn inc(a: bool) -> usize {\nvar n: usize = 0\nif a { n = n + 1 }\nreturn n\n}",
)
INVALID = (
    loop("if ok { n = n + 1 }\nreturn take(r)",
         counter="var n: usize = 0\nlet r = &n",
         prefix="fn take(r:&usize)->usize { return 0 }\n"),
    """fn take(r:&mut Array<usize>) {}
fn run(r:&mut Array<usize>) {
    take(r)
    take(r)
}
""",
    loop("if ok { n = n + 1 }", "let n: usize = 0"),
    loop("if n { n = n + 1 }"),
    loop("if ok { n = n + 1 }", "var n: bool = true"),
    loop("if ok { n = n + 1 }\nreturn wrong"),
    loop("if ok || n { n = n + 1 }"),
    loop("if ok && unknown { n = n + 1 }"),
    loop("if ok { n = n + 1 }", "var n: usize = 18446744073709551616"),
    loop("if ok { n = n + 1 }", "var n: usize = 0\nlet n = 1"),
)


def controls():
    for src, increments, logical in POSITIVE:
        for mode in MODES:
            c = Candidate(src, mode)
            code = c.build(True)
            if mode == "plain":
                before = c.info
            assert c.info == before
            count = sum(tag == "increment" for _, tag, _ in c.effects)
            assert count == (increments if mode in ("update", "both") else 0)
            assert len(c.effects) - count == (logical if mode in ("logic", "both") else 0)
            assert code.count("v_n+=((size_t)") == count
    for src in NEGATIVE:
        normal = Candidate(src, "plain")
        original = normal.build(True)
        for mode in MODES[1:]:
            c = Candidate(src, mode)
            assert c.build(True) == original and c.info == normal.info and not c.effects, src
    for test in (" + ".join(["n"] * 270) + " == 0", " || ".join(["ok"] * 270)):
        text = loop("if " + test + " { n = n + 1 }")
        plain = Compiler(text)
        code = plain.build(True)
        for mode in MODES:
            c = Candidate(text, mode)
            assert c.build(True) == code and c.info == plain.info and not c.effects
    deep_invalid = loop("if " + " + ".join(["n"] * 270) + " == 0 && missing { n = n + 1 }")
    for src in (*INVALID, deep_invalid):
        errors = []
        for mode in MODES:
            try:
                Candidate(src, mode).build(True)
            except Error as e:
                errors.append((e.pos, e.code, e.message, e.related))
        assert len(errors) == len(MODES) and all(e == errors[0] for e in errors), src


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    controls()
    print(len(POSITIVE), len(NEGATIVE), len(INVALID) + 1, "ok")
