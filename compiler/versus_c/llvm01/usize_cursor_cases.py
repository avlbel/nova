"""Extra word-array controls for D93. No timed runs."""
from argparse import ArgumentParser
from pathlib import Path
import re
from struct import pack
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PUT = "items[write] = item"
INC = "write = write + 1"
STEP = "read = read + 1"


def cases(src):
    # @ marks proved stores, $ marks the single proved increment.
    assert src.count(PUT) == src.count(INC) == src.count(STEP) == 1
    marked = src.replace(PUT, "@" + PUT).replace(INC, "write = $write + 1")
    names = marked.replace("items", "buf").replace("write", "dst").replace("read", "i")
    yield "names", names.replace("work", "filter_words").replace("item", "word")
    yield "filter", marked.replace("item > 0", "item != 0 && read < items.len")
    yield "exit", marked.replace("let item", "if read > 3 {return write}\n        let item")
    yield "twice", marked.replace(PUT, PUT + "\n            @" + PUT)
    yield "after", marked.replace(PUT, "items[write] = 42").replace("$write + 1", "$write + 1\n            " + PUT)
    yield "outside", marked.replace("return write", "items[0] = 19\n    return write")
    yield "length", marked.replace("return write", "return items.len")
    helper = "fn kept(v:usize)->bool{return v != 0}\n"
    yield "call", helper + src.replace("item > 0", "kept(item)")
    for label, old, new in (
        ("reversed", "read < items.len", "items.len > read"),
        ("conjunction", "read < items.len", "read < items.len && read < 32"),
        ("init-dst", "write: usize = 0", "write: usize = 1"),
        ("init-src", "read: usize = 0", "read: usize = 1"),
        ("twice-step", INC, INC + "\n            " + INC),
        ("commuted", INC, "write = 1 + write"),
        ("conditional", STEP, "if read > 0 {" + STEP + "}"),
        ("continue", INC, INC + "\n            continue"),
        ("break", INC, INC + "\n            break"),
        ("resize", PUT, "items.remove(0)\n            " + PUT),
        ("other-loop", STEP, "while false {" + STEP + "}\n        " + STEP),
        ("assign-before", "while read", "write = 2\n    while read"),
        ("assign-after", "return write", "write = 0\n    return write"),
    ):
        assert src.count(old) == 1
        yield label, src.replace(old, new)


def messages(ir):
    return {bytes.fromhex(m.replace("\\", "")).decode()
            for m in re.findall(r'constant \[\d+ x i8\] c"([^"]+)"', ir)}


def positions(marked, key):
    return {f"{i}:{row.index(key) + 1}" for i, row in enumerate(marked.splitlines(), 1) if key in row}


def verify(label, marked):
    from llvm_backend01 import backend
    from versus_c.llvm01 import cursor
    text = marked.replace("@", "").replace("$", "")
    sites = positions(marked, "@")
    fn = "filter_words" if label == "names" else "work"
    graph = cursor.checked_graphs(text, library=True)[fn]
    plan = cursor.plan(graph)
    assert bool(plan) == bool(sites), label
    removed = set()
    if plan:
        assert {graph.ops[k].site for k in plan.indices} == sites
        assert len(plan.increments) == 1
        assert {graph.ops[k].site for k in plan.increments} == positions(marked, "$")
        removed = {s + ": Nova trap: index out of range\n\0" for s in sites}
        removed.add(graph.ops[next(iter(plan.increments))].site + ": Nova trap: overflow\n\0")
    plain = backend.lower(text, library=True)[0]
    assert removed <= messages(plain)
    for mode in cursor.MODES:
        ir = cursor.lower(text, mode)
        assert (ir == plain) == (not plan or mode == "llvm"), (label, mode)
        drop = removed if mode in ("bound", "both") else set()
        assert messages(ir) == messages(plain) - drop, (label, mode)
        guards, adds = "icmp uge i64", "call {i64, i1} @llvm.uadd"
        assert plain.count(guards) - ir.count(guards) == (len(sites) if drop else 0)
        assert plain.count(adds) - ir.count(adds) == bool(drop)
    return bool(plan)


def exercise(texts):
    import resource
    import cursor_fault
    import external_check as probe
    from versus_c.llvm01 import cursor
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with TemporaryDirectory() as work:
        tmp = Path(work)
        obj = tmp / "work.o"
        src = tmp / "work.c"
        for label, start, end, size, where in (
            ("init-dst", 7, 7, 1, PUT), ("after", 7, 42, 1, PUT),
            ("outside", 0, 0, 0, "items[0]"), ("length", 0, 0, 0, None),
        ):
            # The existing guard-page driver passes three extra words.
            marked = texts[label].replace(">)", ">, op:usize, i:usize, j:usize)")
            assert verify(label, marked) == (label != "init-dst")
            text = marked.replace("@", "").replace("$", "")
            group = list(cursor_fault.inputs(text, pack("Q", start), pack("Q", end), size, where))
            code = probe.Compiler(text, compact=True).build(True)
            src.write_text(code)
            header = code[:code.index("size_t fn_work(")]
            (tmp / "types.h").write_text(header + "typedef size_t Cell;\ntypedef Array_0_usize A;\n")
            for cc in ("gcc", "clang"):
                probe.build_c(cc, "-c", src, "-o", obj)
                probe.exercise(tmp, label + "-" + cc, cc, obj, group, False)
            for mode in cursor.MODES:
                probe.build.write_object(cursor.lower(text, mode), obj)
                probe.exercise(tmp, label + "-" + mode, "gcc", obj, group, False)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=HERE)
    p.add_argument("--exercise", action="store_true")
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    root = args.root.resolve()
    sys.path[:0] = [str(root), str(root.parents[1])]
    texts = dict(cases((root / "usize_work.nova").read_text()))
    hits = sum(verify(name, text) for name, text in texts.items())
    print(hits, "plans,", len(texts) - hits, "refusals")
    if args.exercise:
        exercise(texts)
