"""Small B4 libraries for testing leading whitespace and emitted trap sites."""


def rows():
    # The left operand is the whole physical line. The operator is on another.
    yield "split-add", b"""fn add(x: usize) -> usize {
    return (
        x
        + 1)
}
"""
    yield "split-index", b"""fn read(a: &Array<usize>, i: usize) -> usize {
    return (
        a
        [i])
}
"""
    yield "split-byte", b"""fn read(s: String, i: usize) -> usize {
    return (
        s
        .byte(i))
}
"""
    yield "split-slice", b"""fn read(s: String, lo: usize, hi: usize) -> usize {
    let v = (
        s
        .slice_bytes(lo, hi))
    return v.byte(0)
}
"""
    # On a single line the RHS and the index appear in a different order in C.
    yield "indexed-store", b"""fn update(a: &mut Array<usize>, i: usize, n: usize) {
    a[i + 1] = a[i] / n
}
"""
    yield "owner-push", b"""fn store(x: usize, n: usize) -> usize {
    var a = Array<usize>()
    a.push(x / n)
    return a[0]
}
"""
    yield "unary", b"""fn negate(x: i32) -> i32 {
    return -x
}
"""
    yield "increment", b"""fn count(start: usize, enabled: bool) -> usize {
    var n = start
    if enabled {
        n = n + 1
    }
    return n
}
"""
    yield "short-circuit", b"""fn check(x: usize, n: usize) -> bool {
    return n != 0 && x / n > 1
}
"""
    # One line and column repeated for both additions.
    yield "repeated", b"""fn sum(a: usize, b: usize, c: usize) -> usize {
    return a + b + c
}
"""
    yield "tabs", b"""fn read(s: String) -> usize {
\t// "1:2" is not a site
 \t  let v = s.slice_bytes(0, 1)
\t\treturn v.byte(0) // "1:2"
}
"""
    # In the next case the source column counts Unicode scalars, not bytes.
    yield "unicode", """fn read(s: String) -> usize {
    if s == "я" { return s.byte(0) }
    return 0
}
""".encode()
    # No site, even though the literal contains spaces, a comment and a marker.
    yield "literal", b"""fn text(s: String) -> bool {
    // keep the next line
    return s == "  //  1:2  " || s == "1:2" // "1:2"
}
"""
    yield "fixed-site", b"""fn twice(x: usize) -> usize {
    let y = x
return y + x
}
"""


def invalid():
    yield "unterminated", b'fn text(s: String) -> bool {\n    return s == "  1:2\n}\n'
    yield "unknown", b"fn read() -> usize {\n\treturn missing\n}\n"
    yield "cycle", b"fn check() -> bool {\n    return false && check()\n}\n"
    yield "two-owners", b"""fn build() -> usize {
    var a = Array<usize>()
    var b = Array<usize>()
    return a.len + b.len
}
"""
    yield "chained-byte", b"""fn read(s: String) -> usize {
    return s.slice_bytes(0, 1).byte(0)
}
"""
