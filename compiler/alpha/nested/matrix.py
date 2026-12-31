"""Directed libraries for A15. Expected results describe the experimental profile."""


def record(name, fields):
    return "struct " + name + " {\n" + "".join(
        f"    f{i}: {kind}\n" for i, kind in enumerate(fields)
    ) + "}\n"


def cases():
    leaf = "struct Leaf { x: i32 }\n"
    box = leaf + "struct Box { a: Leaf }\n"
    other = "struct Twin { x: i32 }\n"
    unit = "struct Unit {}\n"
    pair = leaf + "struct Pair { a: Leaf\nb: Leaf }\n"
    mixed = ("struct Value { item: i32\nready: bool\nsize: usize }\n"
             "struct Flag { ready: bool }\n"
             "struct Entry { live: bool\nv: Value\nn: usize\nf: Flag\nk: i32 }\n")

    yield "smallest", box + "fn unbox(p: Box) -> Leaf { return p.a }\n", "allow"
    yield "call-before-types", "fn wrap(a: Leaf) -> Box { return Box { a: a } }\n" + box, "allow"
    yield "empty-copy", unit + (
        "struct Marker { m: Unit }\n"
        "fn mark() -> Marker { let u = Unit {}\nreturn Marker { m: u } }\n"
        "fn get(p: Marker) -> Unit { return p.m }\n"
    ), "allow"
    yield "nominal-siblings", leaf + other + (
        "struct Both { x: Leaf\ny: Twin }\n"
        "fn join(x: Leaf, y: Twin) -> Both { return Both { y: y, x: x } }\n"
    ), "allow"
    yield "interleaved-headers", leaf + (
        "fn make(x: i32) -> Leaf { return Leaf { x: x } }\n"
        "struct Pair { a: Leaf\nb: Leaf }\n"
        "fn p(x: i32) -> Pair { return Pair { b: make(x), a: make(x + 1) } }\n"
    ), "allow"
    yield "field-like-type", leaf + (
        "struct Holder { Leaf: Leaf }\n"
        "fn f(h: Holder) -> Holder { return Holder { Leaf: h.Leaf } }\n"
    ), "allow"
    yield "mixed-fields", mixed + (
        "fn build(v: Value, f: Flag) -> Entry {\n"
        "    return Entry { f: f, k: v.item, v: v, live: v.ready && f.ready, n: v.size }\n"
        "}\n"
        "fn read(p: Entry) -> i32 { let v: Value = p.v\nreturn v.item }\n"
    ), "allow"
    yield "swap-values", pair + (
        "fn swap(p: Pair) -> Pair { var q = p\nlet a = q.a\nq.a = q.b\nq.b = a\nreturn q }\n"
    ), "allow"
    yield "copy-edit-store", pair + (
        "fn edit(p: Pair) -> Pair { var q = p\nvar a = p.a\na.x = a.x + 1\nq.a = a\nreturn q }\n"
    ), "allow"
    yield "replace-literal", box + (
        "fn f(b: Box) -> Box { var q = b\nq.a = Leaf { x: 7 }\nreturn q }\n"
    ), "allow"
    yield "copy-into-call", box + (
        "fn field(v: Leaf) -> i32 { return v.x }\n"
        "fn read(b: Box) -> i32 { return field(b.a) }\n"
    ), "allow"
    yield "indexed-read", box + (
        "fn take(xs: &Array<Box>, i: usize) -> Leaf { return xs[i].a }\n"
    ), "allow"
    yield "indexed-write", box + (
        "fn put(xs: &mut Array<Box>, i: usize, v: Leaf) { xs[i].a = v }\n"
    ), "allow"
    yield "indexed-copy", pair + (
        "fn copy(xs: &mut Array<Pair>, i: usize, j: usize) { xs[i].b = xs[j].a }\n"
    ), "allow"
    yield "array-push", box + "fn put(xs: &mut Array<Box>, p: Box) { xs.push(p) }\n", "allow"

    # No fixed-size charge for flat records. Charge each occurrence in a new record.
    for n in (128, 129, 256):
        yield f"flat-{n}", record("Wide", ["bool"] * n) + (
            "fn keep(w: Wide) -> Wide { return w }\n"
        ), "allow"
    for n in (127, 128, 129):
        expected = "allow" if n <= 128 else "signature"
        take = "fn get(p: Wide) -> Leaf { return p.f0 }\n"
        yield f"one-child-{n}", record("Leaf", ["i32"] * n) + record("Wide", ["Leaf"]) + take, expected
        yield f"empty-{n}", unit + record("Wide", ["Unit"] * n) + (
            "fn get(p: Wide) -> Unit { return p.f0 }\n"
        ), expected
        for position, fields in [("first", ["Leaf"] + ["usize"] * (n - 1)),
                                 ("last", ["usize"] * (n - 1) + ["Leaf"])]:
            yield f"child-{position}-{n}", leaf + record("Wide", fields) + (
                "fn keep(p: Wide) -> Wide { return p }\n"
            ), expected
        yield f"repeated-{n}", record("Leaf", ["i32", "bool", "usize"]) + (
            record("Wide", ["Leaf"] * 42 + ["bool"] * (n - 126)) + take
        ), expected
    yield "independent-limits", record("Leaf", ["usize"] * 64) + (
        record("Left", ["Leaf", "Leaf"]) + record("Right", ["Leaf", "Leaf"]) +
        "fn convert(p: Left) -> Right { return Right { f0: p.f1, f1: p.f0 } }\n"
    ), "allow"

    ok = "fn keep() -> bool { return true }\n"
    for label, src in [
        ("self", "struct Loop { next: Loop }\n"),
        ("self-after-flat", leaf + "struct Loop { a: Leaf\nnext: Loop }\n"),
        ("mutual", "struct X { y: Y }\nstruct Y { x: X }\n"),
        ("forward", "struct Box { a: Leaf }\n" + leaf),
        ("forward-empty", "struct Box { a: Unit }\n" + unit),
        ("depth-two", box + "struct Outer { b: Box }\n"),
        ("depth-two-empty", unit + "struct Box { u: Unit }\nstruct Outer { b: Box }\n"),
        ("depth-two-last", leaf + "struct Box { i: usize\na: Leaf }\nstruct Outer { b: Box }\n"),
        ("depth-two-mixed", mixed + "struct Outer { i: i32\nf: Flag\ne: Entry }\n"),
        ("function-type", leaf + "struct Outer { a: Leaf\nk: keep }\n"),
        ("child-string", "struct Leaf { x: String }\nstruct Box { a: Leaf }\n"),
    ]:
        yield label, src + ok, "signature"
    for label, kind in [("string", "String"), ("unknown", "Missing"), ("ref", "&Leaf"),
                        ("mut-ref", "&mut Leaf"), ("array", "Array<Leaf>"),
                        ("array-ref", "&Array<Leaf>"), ("array-mut", "&mut Array<i32>")]:
        yield label, leaf + f"struct Box {{ a: Leaf\nb: {kind} }}\n" + ok, "signature"

    # Same accepted schemas. The first six fail the old expression shape checks.
    for label, body in [
        ("chained-read", "fn read(p: Box) -> i32 { return p.a.x }"),
        ("chained-write", "fn set(p: Box) -> Box { var q = p\nq.a.x = 1\nreturn q }"),
        ("indexed-chain", "fn read(xs: &Array<Box>) -> i32 { return xs[0].a.x }"),
        ("inline-child", "fn make() -> Box { return Box { a: Leaf { x: 0 } } }"),
        ("call-projection", "fn id(b: Box) -> Box { return b }\nfn f(p: Box) -> Leaf { return id(p).a }"),
        ("argument-literal", "fn id(b: Leaf) -> Leaf { return b }\nfn f() -> Leaf { return id(Leaf { x: 0 }) }"),
        ("wrong-child", "fn f(t: Twin) -> Box { return Box { a: t } }"),
        ("wrong-return", "fn f(b: Box) -> Twin { return b.a }"),
        ("wrong-store", "fn f(b: Box, t: Twin) -> Box { var q = b\nq.a = t\nreturn q }"),
        ("scalar-child", "fn f() -> Box { return Box { a: 1 } }"),
        ("missing-label", "fn f() -> Box { return Box {} }"),
        ("wrong-label", "fn f(v: Leaf) -> Box { return Box { b: v } }"),
        ("unknown-field", "fn f(b: Box) -> Leaf { return b.x }"),
        ("immutable-local", "fn f(b: Box, v: Leaf) { let q = b\nq.a = v }"),
        ("immutable-param", "fn f(b: Box, v: Leaf) { b.a = v }"),
        ("shared-array", "fn f(xs: &Array<Box>, v: Leaf) { xs[0].a = v }"),
        ("wrong-index", "fn f(xs: &Array<Box>) -> Leaf { return xs[true].a }"),
        ("wrong-element", "fn f(xs: &mut Array<Box>, t: Twin) { xs[0].a = t }"),
        ("exclusive-overlap", "fn store(xs: &mut Array<Box>, v: Leaf) { xs[0].a = v }\n"
                              "fn f(xs: &mut Array<Box>) { store(&mut xs, xs[0].a) }"),
    ]:
        yield label, box + other + body + "\n", "reject"
    yield "duplicate-label", pair + "fn f(v: Leaf) -> Pair { return Pair { a: v, a: v } }\n", "reject"
