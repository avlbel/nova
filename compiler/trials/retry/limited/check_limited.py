"""Structural controls for the limited inliner. No C compiler or timer required."""
from hashlib import sha256
import json
from pathlib import Path
import re

from limited import ARMS, LEVELS, Compiler, choose, emit, targeted, units
from native_loop import TASKS, inputs, module, wrapper
import targeted as reference

PROGRAM = """struct Row {
    a: usize
    b: usize
    c: usize
}
fn quotient(x: Row, d: usize) -> Row {
    var y = x
    y.a = y.a / d
    return y
}
fn debit(x: Row, d: usize, k: usize) -> Row {
    var y = quotient(x, d)
    y.b = y.b - k
    return y
}
fn step(x: Row, d: usize, k: usize) -> Row {
    let a = quotient(x, d)
    let b = debit(a, d, k)
    return quotient(b, d)
}
fn run(n: usize, d: usize, k: usize) -> usize {
    var r = Row { a: 64, b: 5, c: 1 }
    var i: usize = 0
    while i < n {
        r = step(r, d, k)
        i = i + 1
    }
    return r.a + r.b + r.c
}
"""


def compile_nova(text):
    c = Compiler(text, opt_ranges=True)
    return c, c.build(library=True)


def controls():
    c, stock = compile_nova(PROGRAM)
    lines = {k: body.count("\n") for k, body in c.done.items()}
    cost = lines["step"] + 2 * lines["quotient"] + lines["debit"]
    direct, plan = choose(c, stock, "run", levels=2)
    assert plan == {"run": {"step": (cost, 2)}}
    assert direct.count("nv_transfer_quotient(") == 3  # definition and two direct sites
    assert direct.count("fn_quotient(") == stock.count("fn_quotient(") + 1
    assert targeted(c, stock, "run")[1] == {"run": {"step": (cost + lines["quotient"], 3)}}
    root, plan = choose(c, stock, "run")
    assert plan == {"run": {"step": (lines["step"], 1)}}
    assert root.count("nv_transfer_") == 2 and "nv_transfer_step(" in root
    renamed = PROGRAM.replace("step", "act").replace("run", "work")
    for level in LEVELS.values():
        assert set(emit(renamed, "work", levels=level)[1]["work"]) == {"act"}
        for owner in ("absent", "step"):
            assert choose(c, stock, owner, levels=level) == (stock, {})
        for bad in (stock + "\n", "/* nv_transfer_ */\n" + stock):
            assert choose(c, bad, "run", levels=level) == (bad, {})
    for level in (0, 3):
        assert choose(c, stock, "run", levels=level) == (stock, {})
    site = "r = step(r, d, k)"
    leaf = PROGRAM.replace(site, "r = quotient(r, d)")
    assert emit(leaf, "run", levels=2) == emit(leaf, "run")
    assert emit(leaf, "run")[1]["run"]["quotient"] == (lines["quotient"], 1)
    for options in ({"static_lanes": True}, {"loop_ir": "portable"}):
        other = Compiler(PROGRAM, opt_ranges=True, **options)
        original = other.build(library=True)
        for level in LEVELS.values():
            assert choose(other, original, "run", levels=level) == (original, {})
    for text in (
        PROGRAM.replace("    return r.a", "    " + site + "\n    return r.a"),
        PROGRAM.replace(site, site + "\n        " + site),
        PROGRAM.replace(site, site + "\n        r = debit(r, d, k)"),
        PROGRAM.replace(site, "let other = r\n        r = step(other, d, k)"),
        PROGRAM.replace("while i < n", "while false { i = i + 1 }\n    while i < n"),
        PROGRAM.replace("var y = x", "var y = x\n    while false { y = x }"),
        PROGRAM.replace("    c: usize\n", "").replace(", c: 1", "").replace(" + r.c", ""),
    ):
        changed, original = compile_nova(text)
        for level in LEVELS.values():
            assert choose(changed, original, "run", levels=level) == (original, {})


def reconstruct(c, stock, owner, key, arm):
    """Expand ordinary C calls by occurrence, independently of the optimizer's AST plan."""
    pending = [(key, 1)]
    copies = set()
    expanded = height = 0
    while pending:
        name, level = pending.pop()
        copies.add(name)
        expanded += c.done[name].count("\n")
        height = max(level, height)
        if arm == "targeted" or level < LEVELS[arm]:
            calls = re.findall(r"\bfn_(\w+)\(", c.done[name])[1:]
            pending.extend((child, level + 1) for child in calls)

    expected = [stock.removesuffix("".join(c.done.values()))]
    for name, body in c.done.items():
        if name == owner:
            assert body.count("fn_" + key + "(") == 1
            body = body.replace("fn_" + key + "(", "nv_transfer_" + key + "(")
        expected.append(body)
        if name in copies:
            all_calls = arm == "targeted" or (arm == "direct" and name == key)
            expected.append("static inline __attribute__((always_inline)) " +
                            body.replace("fn_", "nv_transfer_", -1 if all_calls else 1))
    unique = sum(c.done[k].count("\n") for k in copies)
    return "".join(expected), (len(copies), unique, expanded, height)


def audit(c, stock, owner, key):
    full, stats = reconstruct(c, stock, owner, key, "targeted")
    assert targeted(c, stock, owner) == (full, {owner: {key: stats[2:]}})
    yield "targeted", full, stats
    for arm, level in LEVELS.items():
        code, counts = reconstruct(c, stock, owner, key, arm)
        expect = code, {owner: {key: counts[2:]}}
        assert choose(c, stock, owner, levels=level) == expect
        exact = dict(limit=stats[2], depth=stats[3], budget=counts[2])
        assert choose(c, stock, owner, levels=level, **exact) == expect
        for param, value in exact.items():
            low = {**exact, param: value - 1}
            assert choose(c, stock, owner, levels=level, **low) == (stock, {})
        yield arm, code, counts


def wallets():
    folder = Path(reference.__file__).parent / "checks"
    old = [json.loads(s) for s in (folder / "checked.jsonl").read_text().splitlines()]
    files = inputs()
    assert set(files) == set(range(6))
    print("task", "block", "arm", "copies", "unique_lines", "expanded_lines",
          "depth", "unit_bytes", sep="\t")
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
            print(task, block, "stock", 0, 0, 0, 0, len(raw["stock"]), sep="\t")
            for arm, code, stats in audit(c, stock, task, "apply_event"):
                assert code.count(c.done["simulate"]) == 1
                assert raw[arm] == (code + bridge).encode()
                if arm in LEVELS:
                    assert emit(text, task, levels=LEVELS[arm])[0] == code
                print(task, block, arm, *stats, len(raw[arm]), sep="\t")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    controls()
    assert len(list(audit(*compile_nova(PROGRAM), "run", "step"))) == 3
    wallets()
