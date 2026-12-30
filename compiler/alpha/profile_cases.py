"""A4. Independently labelled, ordinary libraries for the --stream type boundary."""
from itertools import permutations, product


STATE = "struct State { count: usize }"
START = "fn start() -> State { return State { count: 0 } }"
READ = "&Array<usize>"
WRITE = "&mut Array<usize>"
FEED = f"fn feed(s: State, src: {READ}, dst: {WRITE}) -> State {{ return s }}"
FINISH = f"fn finish(s: State, buf: {WRITE}) -> usize {{ return 0 }}"
BASE = (STATE, START, FEED, FINISH)
OTHER = "struct Cell { count: usize }"
MAIN = "fn main() -> i32 { return 0 }"


def examples():
    # reason=None means accept. The first failing requirement determines
    # the reason, regardless of textual order.
    for order in permutations(range(4)):
        yield "order-" + "".join(map(str, order)), None, [BASE[i] for i in order]
    yield "empty", None, ["struct State {}", START.replace(" count: 0 ", ""), FEED, FINISH]
    yield "flat", None, [OTHER, "struct State { x: i32\ny: bool\nz: usize }",
                         START.replace("count: 0", "x: 2, y: true, z: 0"), FEED, FINISH]
    yield "names", None, [STATE, START, FEED.replace("src:", "finish:").replace("dst:", "main:"),
                          FINISH.replace("buf:", "feed:")]
    yield "not-main", None, ["struct main { x: usize }", *BASE]
    yield "extra", None, [OTHER, "fn main2(feed: Cell) -> Cell { return feed }",
                          START, "fn feed2() {}", STATE, FINISH, FEED]
    yield "layout", None, ["// α 🌐 fn main() {}", STATE, START, FINISH, "  " + FEED]
    for name in ("start", "feed", "finish"):
        for suffix in ("", "2"):
            rows = [s for s in BASE if not s.startswith("fn " + name)]
            if suffix:
                rows.append(f"fn {name}{suffix}() {{}}")
            else:
                rows.append(f"struct {name} {{}}")
            yield "missing-" + name + suffix, name, rows
    other = [s.replace("State", "Cell") for s in BASE]
    yield "missing-State", "State", other
    yield "function-State", "State", ["fn State() {}", *other]
    yield "only-record", "start", [STATE]
    yield "hidden-finish", "finish", [STATE, START, FEED, "// авария " + FINISH]
    yield "no-state-or-functions", "State", [OTHER]
    yield "main", "main", [*BASE, MAIN]
    yield "main-only", "main", [MAIN]
    yield "main-before-State", "main", [*other, "   " + MAIN]

    # All eight combinations have the same C function types.
    for i, j, k in product(range(2), repeat=3):
        a, b, c = [(READ, WRITE)[v] for v in (i, j, k)]
        feed = f"fn feed(s: State, src: {a}, dst: {b}) -> State {{ return s }}"
        finish = FINISH.replace(WRITE, c)
        reason = "feed" if (i, j) != (0, 1) else "finish" if not k else None
        yield f"rights-{i}{j}{k}", reason, [STATE, START, finish, "  " + feed]

    feed_args = ("s: State", "src: " + READ, "dst: " + WRITE)
    args = ", ".join(feed_args)
    for i, order in enumerate(permutations(feed_args)):
        if i:
            yield f"arg-order-{i}", "feed", [STATE, START, FEED.replace(args, ", ".join(order)), FINISH]
    swaps = FINISH.replace("s: State, buf: " + WRITE, "buf: " + WRITE + ", s: State")
    yield "arg-order-finish", "finish", [STATE, START, FEED, swaps]
    for typ in ("Cell", "usize", "i32", "bool", "String"):
        feed = FEED.replace("s: State", "s: " + typ).replace("return s", "return start()")
        yield "feed-value-" + typ, "feed", [OTHER, STATE, START, feed, FINISH]
        finish = FINISH.replace("s: State", "s: " + typ)
        yield "finish-value-" + typ, "finish", [OTHER, STATE, START, FEED, finish]
    for typ in ("i32", "bool", "State", "Cell"):
        for index, (fn, ty) in enumerate(((FEED, READ), (FEED, WRITE), (FINISH, WRITE))):
            changed = fn.replace(ty, ty.replace("usize", typ))
            rows = [OTHER, STATE, START, FEED, FINISH]
            rows[rows.index(fn)] = changed
            yield f"element-{index}-{typ}", "finish" if index == 2 else "feed", rows
    for i, (fn, ty) in enumerate(((FEED, READ), (FEED, WRITE), (FINISH, WRITE))):
        rows = list(BASE)
        rows[rows.index(fn)] = fn.replace(ty, "usize")
        yield f"by-value-{i}", "finish" if i == 2 else "feed", rows

    for name, row, edits in (
        ("start", START, [START.replace("()", "(n: usize)"), "fn start() {}",
                          START.replace("State", "Cell"), "fn start() -> usize { return 0 }"]),
        ("feed", FEED, ["fn feed() -> State { return start() }",
                        FEED.replace(", dst: " + WRITE, ""), FEED.replace(")", ", n: bool)"),
                        FEED.split(" ->")[0] + " {}", FEED.split(" ->")[0] + " -> i32 { return 0 }",
                        FEED.split(" ->")[0] + " -> Cell { return Cell { count: 0 } }"]),
        ("finish", FINISH, ["fn finish() -> usize { return 0 }",
                            FINISH.replace(", buf: " + WRITE, ""), FINISH.replace(")", ", n: i32)"),
                            FINISH.split(" ->")[0] + " {}", FINISH.replace("-> usize", "-> i32"),
                            FINISH.replace("-> usize { return 0", "-> bool { return false")]),
    ):
        for i, changed in enumerate(edits):
            rows = [OTHER, *BASE]
            rows[rows.index(row)] = changed
            yield f"signature-{name}-{i}", name, rows

    bad_feed = FEED.replace(READ, WRITE)
    bad_finish = FINISH.replace(WRITE, READ)
    bad_start = START.replace("()", "(n: bool)")
    yield "feed-before-finish", "feed", [bad_finish, STATE, bad_feed, START]
    yield "start-before-feed", "start", [bad_finish, bad_feed, STATE, bad_start]
    yield "main-before-start", "main", [STATE, bad_start, bad_feed, bad_finish, "  " + MAIN]
    yield "absent-start-first", "start", [bad_finish, STATE, bad_feed]
    yield "crlf", "feed", ["// α 🌐 " + FEED, FINISH, STATE, START, "\t  " + bad_feed]


def profile_cases():
    """Yield (label, bytes, reason, pos, span). Last three are None on success."""
    for label, reason, rows in examples():
        sep = "\r\n" if label == "crlf" else "\n"
        source = (sep.join(rows) + sep).encode("utf-8")
        if reason is None:
            yield label, source, None, None, None
            continue
        pos, span = "EOF", [len(source), len(source)]
        marker = b"fn " + reason.encode("ascii") + b"("
        offset = 0
        for number, row in enumerate(source.splitlines(keepends=True), 1):
            if reason != "State" and row.lstrip().startswith(marker):
                indent = len(row) - len(row.lstrip())
                pos = f"{number}:{indent + 1}"
                span = [offset + indent, offset + indent + 2]
                break
            offset += len(row)
        yield label, source, reason, pos, span
