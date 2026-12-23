"""Verify the exact dictionary accessed by reject and independently compare Python."""

from collections import Counter
import sys


def cases():
    yield "fn f(a: i32, a: bool) {}", 2
    yield "fn f() {}\nfn f(", 2
    yield "fn f(a: int[3..2]) {}", 11
    yield "fn f(x: int[18446744073709551616..2]) {}", 10
    yield "fn f(x: int[3..bad]) {", 10
    yield "fn f(a: Array<i32>=1) {}", 7
    yield "fn f() -> Array<i32>= {}", 15
    yield "fn f(x: Array<Array<i32>=0) {}", 5
    yield "fn f(a: ", 1
    yield "fn f() { return \x00\n", 1
    yield 'fn f() { let x = "\\uD800" }', 21
    yield 'fn g() { return "é🙂" }\r\nfn g(b', 2
    yield "fn f() { let a = 1 < 2 < 3 }\nfn f(", 22
    yield "fn f(x: int[0..", 12
    yield "fn f(x: int[0..1]) { let x = 1 }", 0
    yield "fn f() { return 🙂 }", 1
    yield "fn f " + "x" * 32768, 16
    for n in (0, 1, 16, 1024, 65536, 262144):
        yield "@" + "!" * n, 1


def check(mod, reference, result):
    counts = Counter()
    saved = []
    for source, status in cases():
        step, items, h, fields, stmts, exprs, values = mod._native.parse(source)
        expected = reference(source).items
        assert step[0] == status, (source[:40], step, status)
        counts[status] += 1
        if status:
            _, at, first, split = step
            if split:
                assert expected[at][0] == ">="
            assert not (h or fields or stmts or exprs or values)
            indices = set()

            class Trace:
                def __getitem__(self, i):
                    indices.add(i)
                    return expected[i]

            try:
                mod.reject(Trace(), step)
            except mod.Error:
                pass
            else:
                raise AssertionError(step)
            assert isinstance(items, dict), (step, len(items))
            assert 0 < len(items) <= 2 and items == {i: expected[i] for i in indices}
            if source.startswith("@"):
                size = sys.getsizeof(items) + sum(
                    sys.getsizeof(x) for k, v in items.items() for x in (k, v, *v)
                )
                print(len(source), len(expected), len(items), size)
            saved.append((items, items.copy()))
        else:
            assert items == expected
        assert result(mod.Parser, source) == result(reference, source)
    assert all(items == old for items, old in saved)
    print("error transfer", sum(counts.values()), dict(counts), flush=True)
