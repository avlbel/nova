"""A9. Synthetic stream modules with independent expected insertion offsets."""

LIMIT = 131072
API = """struct State {
    x: usize
    y: usize
    z: usize
}
fn start() -> State { return State { x: 1, y: 2, z: 3 } }
fn feed(s: State, src: &Array<usize>, dst: &mut Array<usize>) -> State { return s }
"""
END = "fn finish(s: State, p: &mut Array<usize>) -> usize"
PUT = "fn put(n: usize, dst: &mut Array<usize>) -> usize { return 7 }\n"
CALL = "put(s.x, @p)\n"
PUSH = "p.push(13)\n"
PAIR = CALL + PUSH
FIXED = PAIR.replace("@", "&mut ")


def function(lines, head=END, tail="return 0"):
    return head + " {\n" + lines + tail + "\n}\n"


def program(lines=PAIR, helper=PUT, tail="return 0"):
    return API + helper + function(lines, tail=tail)


def marked(name, text, group):
    # Each @ is an insertion point specified by the author of the fixture.
    # Count bytes before it, including earlier comments and existing borrows.
    chunks = text.encode("utf-8").split(b"@")
    source = b"".join(chunks)
    offsets = []
    pos = 0
    for chunk in chunks[:-1]:
        pos += len(chunk)
        offsets.append(pos)
    assert 1 <= len(offsets) <= 8 and len(source) + 5 * len(offsets) <= LIMIT
    return name, source, tuple(offsets), group


def silent(name, text, group):
    return name, text.replace("@", "").encode("utf-8"), (), group


def cases():
    """Yield (label, original bytes, byte offsets for '&mut ', category)."""
    # All subsets of already repaired calls, including a non-prefix subset.
    for mask in range(8):
        body = ""
        for i, field in enumerate("xyz"):
            borrow = "&mut " if mask & (1 << i) else "@"
            body += f"put(s.{field}, {borrow}p)\np.push({i + 1})\n"
        make = silent if mask == 7 else marked
        yield make(f"subset-{mask:03b}", program(body), "subset")

    for n in (1, 2, 7, 8, 9):
        make = marked if n <= 8 else silent
        yield make(f"sites-{n}", program(PAIR * n), "count")
    yield marked("eight-plus-fixed", program(PAIR * 4 + FIXED + PAIR * 4), "count")
    yield silent("nine-plus-fixed", program(FIXED + PAIR * 9), "count")

    # Fill the prefix to force large original offsets. Both snapshots must fit.
    for n in (1, 8):
        src = program(PAIR * n)
        for extra in (-1, 0, 1):
            size = LIMIT - 5 * n + extra
            text = " " * (size - len(src.replace("@", ""))) + src
            make = marked if extra <= 0 else silent
            yield make(f"bytes-{size}", text, "size")
    for size in (LIMIT - 1, LIMIT, LIMIT + 1):
        yield silent(f"bytes-{size}", program().replace("@", "").ljust(size), "size")

    # Distinguish identifiers in different namespaces, even with equal spellings.
    yield marked("same-name", program("put(s.x, @put)\nput.push(0)\n")
                 .replace("p: &mut", "put: &mut"), "names")
    yield marked("field-name", program("put(s.x, @x)\nx.push(9)\n")
                 .replace("p: &mut", "x: &mut"), "names")
    yield marked("renamed", program().replace("put", "add_503").replace("s.x", "s.z")
                 .replace("p:", "buffer7:").replace("@p", "@buffer7")
                 .replace("p.push(13)", "buffer7.push(18446744073709551615)"), "names")
    yield marked("procedure", program(helper="fn put(n: usize, a: &mut Array<usize>) {}\n"),
                 "callee")
    yield marked("two-callees", program(PAIR + PAIR.replace("put", "put2"),
                 PUT + PUT.replace("put", "put2")), "callee")
    yield marked("reordered", PUT + API + function(PAIR, tail="return 8"), "layout")
    yield marked("compact", program("put(s.x,@p)\np.push(0)\n").rstrip(), "layout")
    spaced = ("// ⚙ put(s.x, p)\n\tput (s . y, // p) ещё один\n\t@p ) // p.push(4)\n"
              "\n\tp . push ( 001 )\n" + FIXED.replace("&mut ", "&  mut   ") +
              "// λ🚀\n" + PAIR)
    yield marked("split-crlf", program(spaced).replace("\n", "\r\n"), "layout")
    yield marked("multibyte-digit", program(PAIR.replace("13", "٧") + PAIR), "layout")
    yield marked("decoys", "// fn put(x: bool) { }\n" + program(PAIR + "// put(s.x, p)\n")
                 + "// p.push(0)", "layout")

    # Keep a complete stream interface even when the affected function is an
    # unrelated helper. Vary scalar, array element, result and parameter order.
    api = API + function("")
    for scalar in ("i32", "bool", "usize"):
        helper = PUT.replace("n: usize", "n: " + scalar)
        for element in ("i32", "usize"):
            typ = f"&mut Array<{element}>"
            head = f"fn relay(p: {typ}, v: {scalar}, w: usize) -> i32"
            code = helper.replace("&mut Array<usize>", typ) + function(
                PAIR.replace("s.x", "v"), head, "return 83")
            yield marked(f"scalar-{scalar}-{element}", code + api, "scalar")
    for scalar, value in (("i32", "5"), ("bool", "true")):
        body = program(PAIR, PUT.replace("n: usize", "n: " + scalar))
        yield marked("field-" + scalar, body.replace("x: usize", "x: " + scalar)
                     .replace("x: 1", "x: " + value), "field")
    # This x has a different type from State.x.
    box = "struct Box { x: bool }\n"
    dispatch = "fn dispatch(a: &Array<i32>, s: Box, p: &mut Array<usize>) -> usize"
    yield marked("other-record", api + box + PUT.replace("n: usize", "n: bool")
                 + function(PAIR, dispatch), "field")
    yield silent("different-record", api + box + PUT + function(PAIR, dispatch), "argument")

    # A bare final transfer can be legal in Nova, even if B4 refuses it.
    yield silent("last-use", program(CALL), "transfer")
    yield silent("prior-use-only", program(PUSH + CALL), "transfer")
    yield silent("fixed-then-last-use", program(FIXED + CALL), "transfer")
    yield silent("pair-then-last-use", program(PAIR + CALL), "transfer")
    two = "fn mix(s: State, p: &mut Array<usize>, q: &mut Array<usize>) -> usize"
    other = PAIR.replace("@p", "@q").replace("p.push", "q.push")
    for label, body in (
        ("other-push", CALL + "q.push(5)\n"),
        ("other-input", "put(s.x, q)\n" + PUSH),
        ("other-later", PAIR + other),
        ("other-after-fixed", FIXED + other),
        ("crossed", CALL + "q.push(5)\nput(s.x, q)\n" + PUSH),
    ):
        yield silent(label, api + PUT + function(body, two), "receiver")

    # Some of these are repairable by reborrowing. Their surface forms lie
    # outside this experiment, even if the parsed trees drop parentheses.
    for label, body in (
        ("parentheses", "put(s.x, (p))\n" + PUSH),
        ("nested-parentheses", "put(s.x, ((p)))\n" + PUSH),
        ("parenthesized-receiver", CALL + "(p).push(13)\n"),
        ("parenthesized-prefix", "put(s.x, &mut (p))\n" + PUSH + PAIR),
        ("parenthesized-borrow", "put(s.x, (&mut p))\n" + PUSH + PAIR),
        ("literal", PAIR.replace("s.x", "4")),
        ("arithmetic", PAIR.replace("s.x", "s.x + 1")),
        ("array-length", PAIR.replace("s.x", "p.len")),
        ("index", PAIR.replace("s.x", "p[0]")),
        ("local", "let v = s.x\n" + PAIR.replace("s.x", "v")),
        ("moved-parameter", "let q = p\n" + other),
        ("nested-call", "put(put(s.x, &mut p), p)\n" + PUSH),
        ("bound-call", "let n = " + PAIR),
        ("before", PUSH + PAIR),
        ("between", CALL + "let x = 1\n" + PUSH),
        ("after", PAIR + PUSH),
        ("push-expression", CALL + "p.push(1 + 2)\n"),
        ("push-field", CALL + "p.push(s.y)\n"),
        ("wrong-method", CALL + "p.pop(13)\n"),
        ("push-arity", CALL + "p.push(1, 2)\n"),
        ("if", "if true {\n" + PAIR + "}\n"),
        ("while", "while false {\n" + PAIR + "}\n"),
        ("loop", "loop {\n" + PAIR + "break\n}\n"),
        ("nested-later", PAIR + "if false {\n" + PAIR + "}\n"),
        ("shared-then-bare", PAIR.replace("@p", "&p") + PAIR),
    ):
        yield silent(label, program(body), "shape")
    for label, tail in (("no-return", ""), ("nonliteral-return", "return s.z"),
                        ("extra-return", "return 0\nreturn 1")):
        yield silent(label, program(tail=tail), "shape")

    for label, body, helper in (
        ("unknown", PAIR.replace("put", "other"), PUT),
        ("missing-arg", "put(p)\n" + PUSH, PUT),
        ("extra-arg", "put(s.x, 3, p)\n" + PUSH, PUT),
        ("unary", "put(p)\n" + PUSH, PUT.replace("n: usize, ", "")),
        ("ternary", "put(s.x, 3, p)\n" + PUSH, PUT.replace("dst:", "b: usize, dst:")),
        ("nonfinal", "put(p, s.x)\n" + PUSH, "fn put(d: &mut Array<usize>, n: usize) {}\n"),
        ("record", PAIR.replace("s.x", "s"), PUT.replace("n: usize", "n: State")),
        ("first-type", PAIR, PUT.replace("n: usize", "n: bool")),
        ("unknown-field", PAIR.replace("s.x", "s.k"), PUT),
        ("element", PAIR, PUT.replace("Array<usize>", "Array<i32>")),
        ("shared-formal", PAIR, PUT.replace("&mut", "&")),
        ("value-formal", PAIR, PUT.replace("&mut Array<usize>", "usize")),
        ("bad-second", PAIR + PAIR.replace("s.x", "false"), PUT),
        ("push-type", CALL + "p.push(true)\n", PUT),
        ("push-overflow", CALL + "p.push(18446744073709551616)\n", PUT),
    ):
        yield silent(label, program(body, helper), "argument")
    yield silent("shared-actual", program().replace("p: &mut", "p: &"), "argument")
    string = "fn relay(s: String, p: &mut Array<usize>) -> usize"
    yield silent("string-length", api + PUT + function(PAIR.replace("s.x", "s.len"), string),
                 "shape")
    boolean = "fn relay(v: usize, p: &mut Array<bool>) -> usize"
    body = PAIR.replace("s.x", "v").replace("13", "false")
    yield silent("bool-push", api + PUT.replace("<usize>", "<bool>")
                 + function(body, boolean), "shape")

    # Check order independently from whether an edit would pass the profile.
    yield silent("forward", API + function(PAIR) + PUT, "forward")
    yield silent("forward-second", API + PUT + function(PAIR + PAIR.replace("put", "more"))
                 + PUT.replace("put", "more"), "forward")
    prior = "fn first() -> usize { return next() }\nfn next() -> usize { return 1 }\n"
    yield silent("forward-prior", prior + program(), "forward")
    yield silent("recursive", API + function("finish(s, p)\n" + PUSH), "forward")
    rival = function(PAIR, END.replace("finish", "also"))
    terminal = function(CALL, END.replace("finish", "also"))
    other_error = "fn bad() -> usize { return unknown }\n"
    for label, src in (
        ("prior-error", other_error + program()),
        ("later-error", program() + other_error),
        ("prior-body", API + PUT + terminal + function(PAIR)),
        ("later-body", program() + terminal),
        ("two-bodies", program() + rival),
        ("callee-body", program(helper=PUT.replace("return 7", "return false"))),
        ("bad-signature", program() + "fn extra(arg: Unresolved) {}\n"),
        ("wrong-start", program().replace("start()", "start(v: bool)")),
        ("no-feed", program().replace("fn feed", "fn missing")),
        ("main", program() + "fn main() -> i32 { return 0 }\n"),
        ("duplicate", program() + PUT),
        ("truncated", program() + "fn incomplete("),
        ("return-overflow", program(tail="return 18446744073709551616")),
    ):
        yield silent(label, src, "competing")
