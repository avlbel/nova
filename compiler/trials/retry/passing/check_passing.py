"""Structural and refusal checks for private state passing. No native compiler needed."""
from collections import Counter
from copy import copy
from hashlib import sha256
import json
from pathlib import Path
import re
from unittest.mock import patch

from passing import ARMS, LEVELS, Compiler, choose, emit, units
from native_loop import TASKS, inputs, module, wrapper
import targeted as reference

PROGRAM = """struct Row {
    a: usize
    b: usize
    c: usize
}
fn consume(x: Row, d: usize) -> Row {
    var y = x
    y.a = y.a / d
    y.b = y.b - 1
    return y
}
fn mark(x: Row, a: usize, b: usize) -> Row {
    var z = x
    z.c = a + b
    return z
}
fn observe(x: Row, k: usize) -> usize {
    if k == 0 || x.b / k > 0 { return x.b }
    return x.a
}
fn step(x: Row, d: usize, k: usize) -> Row {
    if k == 0 && observe(x, k) > 0 {
        return mark(consume(x, d), x.a, x.b)
    }
    if k == 1 {
        return mark(mark(consume(x, d), x.a, x.b), x.a, x.c)
    }
    return mark(consume(x, d), observe(x, k), k / x.c)
}
fn run(n: usize, d: usize, k: usize, c: usize) -> Row {
    var r = Row { a: 64, b: 2, c: c }
    var i: usize = 0
    while i < n {
        r = step(r, d, k)
        i = i + 1
    }
    return r
}
"""


def compile_nova(text, **options):
    c = Compiler(text, opt_ranges=True, **options)
    return c, c.build(library=True)


def rejected(c, stock):
    for level in LEVELS.values():
        assert choose(c, stock, "run", levels=level) == (stock, {})


def controls():
    renamed = PROGRAM.replace("step", "act").replace("run", "work").replace("Row", "Item")
    renamed = renamed.replace(".b", ".second").replace("    b:", "    second:")
    renamed = renamed.replace("64, b:", "64, second:")
    for level in LEVELS.values():
        assert set(emit(renamed, "work", levels=level)[1]["work"]) == {"act"}
    c, stock = compile_nova(PROGRAM)
    for name in ("absent", "step"):
        assert choose(c, stock, name) == (stock, {})
    for bad in (stock + "\n", "/* slot_ */\n" + stock):
        rejected(c, bad)
    for level in (-1, 2):
        assert choose(c, stock, "run", levels=level) == (stock, {})
    for opts in ({"static_lanes": True}, {"loop_ir": "portable"}, {"array_layout": "reserve"},
                 {"opt_scans": True}):
        rejected(*compile_nova(PROGRAM, **opts))
    unchecked = Compiler(PROGRAM)
    rejected(unchecked, unchecked.build(library=True))
    with patch("passing.Private.definition", side_effect=RecursionError):
        rejected(c, stock)
    for k in ("run", "consume"):
        bad = copy(c)
        bad.info = {**c.info, k: {**c.info[k], "unknown_effects": True}}
        rejected(bad, stock)
    # This producer changed the assignment. The normal C must survive untouched.
    bad = copy(c)
    old = c.done["run"]
    changed = old.replace("v_r=t", "v_r = t")
    assert old != changed
    bad.done = {**c.done, "run": changed}
    rejected(bad, stock.replace(old, changed))
    # A future producer might keep either removed temporary alive.
    # The unmodified module must survive if an extra use is present.
    result, saved = re.search(r"S_Row (t\d+) = fn_step\((t\d+),", old).groups()
    store = f"v_r={result};\n"
    assert old.count(store) == 1
    for tmp in (result, saved):
        changed = old.replace(store, store + f"(void){tmp};\n")
        bad.done = {**c.done, "run": changed}
        rejected(bad, stock.replace(old, changed))
    site = "r = step(r, d, k)"
    declaration = "    var r = Row { a: 64, b: 2, c: c }\n"
    separate = PROGRAM.replace(declaration, "").replace(
        "        " + site, "    " + declaration + "        " + site
    ).replace("    return r", declaration + "    return r")
    for text in (
        separate,
        PROGRAM.replace("i = i + 1", "i = next(i)") +
            "\nfn next(k: usize) -> usize { return k + 1 }\n",
        PROGRAM.replace(site, site + "\n        " + site),
        PROGRAM.replace(site, site + "\n        r = consume(r, d)"),
        PROGRAM.replace(site, "let other = r\n        r = step(other, d, k)"),
        PROGRAM.replace(site, "r = step(r, d, k + 1)"),
        PROGRAM.replace(site, "let view = &r\n        " + site),
        PROGRAM.replace("while i < n", "while false { i = i + 1 }\n    while i < n"),
        PROGRAM.replace("    return r", "    " + site + "\n    return r"),
        PROGRAM.replace("var y = x", "var y = x\n    while false { y = x }"),
        PROGRAM.replace("y.b = y.b - 1", "y.b = x.b - 1"),
        PROGRAM.replace("var y = x", "if d > 2 { var q = x }\n    var y = x"),
        PROGRAM.replace("var y = x", "let alias = &x\n    var y = x"),
        PROGRAM.replace("return y", "return Row { a: y.a, b: y.b, c: y.c }"),
        """struct R { a: usize
b: usize }
fn step(x: R) -> R { return x }
fn run(n: usize) -> R {
    var r = R { a: 1, b: 2 }
    while n > 0 { r = step(r) }
    return r
}
""",
    ):
        rejected(*compile_nova(text))


def audit(c, stock, owner, root, local, record, level):
    """Independently walk ordinary C calls, check private edges and exact public bodies."""
    todo = [(root, 1)]
    reachable = set()
    limit = depth = 0
    while todo:
        key, distance = todo.pop()
        reachable.add(key)
        limit += c.done[key].count("\n")
        depth = max(depth, distance)
        for k in re.findall(r"\bfn_(\w+)\(", c.done[key])[1:]:
            todo.append((k, distance + 1))

    old_serial = c.serial
    code, plan = choose(c, stock, owner, levels=level)
    assert c.serial == old_serial and set(plan) == {owner} and set(plan[owner]) == {root}
    stats = plan[owner][root]
    assert stats["levels"] == level and stats["definitions"] == len(reachable)
    assert stats["expanded"] == limit and stats["depth"] == depth

    # Both samples pass two scalar identifiers. Only the record copy,
    # return temporary and final assignment may disappear from the caller.
    old = c.done[owner].splitlines(keepends=True)
    i, = (i for i, line in enumerate(old) if f" = fn_{root}(" in line)
    assert old[i-3].startswith(f"S_{record} t") and old[i-3].endswith(f" = v_{local};\n")
    args = [line.split()[1] for line in old[i-2:i]]
    call = f"slot_{root}(&v_{local},{','.join(args)});\n"
    body = "".join(old[:i-3] + old[i-2:i] + [call] + old[i+2:])
    public = "".join(body if k == owner else b for k, b in c.done.items())
    header = stock.removesuffix("".join(c.done.values()))
    assert code.startswith(header) and code.endswith(public)
    private = code[len(header):-len(public)]
    parts = re.split(r"(?m)(?=^static )", private)
    assert not parts.pop(0)
    seen = set()
    for part in parts:
        name, *edges = re.findall(r"\bslot_(\w+)\(", part)
        assert name not in seen and name in reachable and set(edges) <= seen
        seen.add(name)
        calls = re.findall(r"\bfn_(\w+)\(", c.done[name])[1:]
        assert Counter(edges) == Counter(calls) and not re.search(r"\bfn_\w+\(", part)
        # Match explicit checks and their positions, including repeated sites.
        traps = r'check\([^\n]*?,"([^"]+)","([0-9]+:[0-9]+)"\);'
        assert re.findall(traps, part) == re.findall(traps, c.done[name])
        assert len(re.findall(traps, part)) == part.count("check(") == c.done[name].count("check(")
        assert ("always_inline" in part) == (name == root and level == 1)
        modifier = "" if c.fns[name][2] == record else "const "
        assert f"slot_{name}({modifier}S_{record} *slot" in part
    assert seen == reachable and private.count("always_inline") == level
    assert private.count("\n") == stats["lines"]
    exact = dict(limit=limit, depth=depth, budget=stats["lines"])
    assert choose(c, stock, owner, levels=level, **exact) == (code, plan)
    for key in exact:
        low = {**exact, key: exact[key] - 1}
        assert choose(c, stock, owner, levels=level, **low) == (stock, {})
    return code, private, stats


def wallets():
    folder = Path(reference.__file__).parent / "checks"
    old = [json.loads(s) for s in (folder / "checked.jsonl").read_text().splitlines()]
    files = inputs()
    assert set(files) == set(range(6))
    print("task", "block", "arm", "definitions", "lines", "expanded", "depth",
          "fields", "copies", "unit_bytes", sep="\t")
    for task in TASKS:
        bridge = "\n" + wrapper(task, True)
        for block in range(6):
            text = module(task, files[block])
            c, stock = compile_nova(text)
            raw, names = units(text, task)
            assert tuple(raw) == ARMS and len(names) == 26 and "fn_simulate" in names
            signature = sha256("\n".join(sorted(names)).encode()).hexdigest()
            assert raw["stock"] == (stock + bridge).encode()
            assert c.done[task].count("index_of(") == (2 if task == "batch" else 0)
            for arm in ("stock", "targeted"):
                rows = [r for r in old if (r["task"], r["block"], r["arm"]) == (task, block, arm)]
                assert len(rows) == 2 and {r["cc"] for r in rows} == {"gcc", "clang"}
                assert all(sha256(raw[arm]).hexdigest() == r["source"] for r in rows)
                assert all(signature == r["exports"] for r in rows)
            attr = b"static inline __attribute__((always_inline)) void slot_apply_event("
            assert raw["carry_root"].count(attr) == 1
            assert raw["carry_root"].replace(attr, b"static void slot_apply_event(") == raw["carry"]
            for arm, level in LEVELS.items():
                code, private, stats = audit(c, stock, task, "apply_event", "state", "Wallet", level)
                assert raw[arm] == (code + bridge).encode()
                assert emit(text, task, levels=level)[0] == code
                assert stats["definitions"] == private.count("S_Wallet") == 18
                assert stats["fields"] == 1 and stats["copies"] == 0
                assert code.count(c.done["simulate"]) == 1
                fields = ("definitions", "lines", "expanded", "depth", "fields", "copies")
                print(task, block, arm, *(stats[k] for k in fields), len(raw[arm]), sep="\t")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    controls()
    for level in LEVELS.values():
        _, private, stats = audit(*compile_nova(PROGRAM), "run", "step", "r", "Row", level)
        assert stats["fields"] == 6 and stats["copies"] == 1
        assert private.count("S_Row copy") == 1
    wallets()
