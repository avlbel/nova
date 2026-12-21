"""Stateful flat record arrays, layout and precise failure comparisons."""

from random import Random

import closed_check
from borrow_check import build_c
from ir01 import checked_graphs
from llvm_backend01 import records
from nova01 import Compiler, ctype
from owner_cases import Case, TOP
from owner_check import execute
from resize_check import site
from verify import HERE

COMPACT = (HERE.parents[1] / "examples/v01/compact.nova").read_text()
MIXED = (HERE / "mixed.nova").read_text()
LAYOUTS = (
    ("bool",),
    ("bool", "bool", "bool"),
    ("i32", "bool"),
    ("usize", "i32", "bool"),
    ("bool", "usize", "i32"),
    ("bool", "i32", "usize", "bool"),
    ("i32", "usize", "usize", "bool", "bool"),
    ("usize", "i32", "bool", "i32", "bool", "usize"),
)


def generated(seed, layout, capacity, steps=24):
    rng = Random(seed)
    types = dict(zip(["len", "b", "c", "d", "e", "f"], layout))
    fields = list(types)
    head = "struct R {\n" + "".join(f"    {k}:{v}\n" for k, v in types.items()) + "}\n"
    head += f"""fn read(a:&Array<R>, i:usize) -> {types["len"]} {{
    return a[i].len
}}
fn move(a:&mut Array<R>, i:usize, j:usize) {{
    a[i]=a[j]
}}
fn append(a:&mut Array<R>, i:usize) {{
    a.push(a[i])
}}
fn drop(a:&mut Array<R>, i:usize) {{
    a.remove(i)
}}
fn main()->i32 {{
    var a=Array<R>()
"""

    def value(ty):
        if ty == "bool":
            return rng.choice(["true", "false"])
        if ty == "i32":
            return str(rng.choice([-(2**31), 0, 2**31 - 1, rng.randint(-9999, 9999)]))
        return str(rng.choice([0, 255, 256, TOP, rng.getrandbits(64)]))

    def literal(row):
        order = rng.sample(fields, len(fields))
        return "R{" + ",".join(f"{k}:{row[k]}" for k in order) + "}"

    body = []
    xs = []
    for step in range(steps):
        options = ["add"] * 4 if len(xs) < capacity else []
        if xs:
            options.extend(["move", "local", "field", "replace", "remove", "shorten"])
            if len(xs) < capacity:
                options.append("append")
            i = rng.randrange(len(xs))
        op = rng.choice(options)
        if op in ("add", "replace"):
            row = {key: value(t) for key, t in types.items()}
            if op == "add":
                xs.append(row)
                body.append(f"a.push({literal(row)})")
            else:
                xs[i] = row
                body.append(f"a[{i}]={literal(row)}")
        elif op == "move":
            j = rng.randrange(len(xs))
            xs[i] = xs[j].copy()
            body.append(f"move(&mut a,{i},{j})")
        elif op == "append":
            xs.append(xs[i].copy())
            body.append(f"append(&mut a,{i})")
        elif op == "remove":
            xs.pop(i)
            body.append(f"drop(&mut a,{i})")
        elif op == "shorten":
            del xs[i:]
            body.append(f"a.truncate({i})")
        else:
            field = rng.choice(fields)
            new = value(types[field])
            xs[i][field] = new
            if op == "local":
                body.extend(
                    [
                        f"var copy{step}=a[{i}]",
                        f"copy{step}.{field}={new}",
                        f"a[{i}]=copy{step}",
                    ]
                )
            else:
                body.append(f"a[{i}].{field}={new}")
        tests = [f"a.len!={len(xs)}"]
        for j, row in enumerate(xs):
            for field, val in row.items():
                expr = f"read(&a,{j})" if field == "len" else f"a[{j}].{field}"
                tests.append(f"{expr}!={val}")
        body.append("if " + " || ".join(tests) + f" {{return {step + 1}}}")
    return Case(
        f"seq-{seed}",
        head + "    " + "\n    ".join(body) + "\n    return 0\n}\n",
        capacity,
    )


def cases(count):
    yield Case("compact", COMPACT, 3)
    yield Case("full", COMPACT, 2, trap=("27:5", "stack capacity"))
    yield Case("mixed", MIXED, 1)
    prefix = (
        MIXED.split("fn main")[0]
        + """fn zero()->i32 {return 0}
fn uzero()->usize {return 0}
fn clear(a:&mut Array<R>)->i32 {
    a.truncate(0)
    return 1
}
fn main()->i32 {
    var a=Array<R>()
"""
    )
    for label, lines, where, why in (
        ("empty", [], "", ""),
        ("first", ["a[0].code=1"], "a[0].code=1", "index out of range"),
        ("invalid", ["a.remove(0)"], "a.remove", "remove"),
        ("grow", ["a.truncate(1)"], "a.truncate(1)", "truncate"),
        ("read", ["let r=a[2]"], "a[2]", "index out of range"),
        ("rhs", ["a[2].code=7/zero()"], "7/zero()", "zero divisor"),
        (
            "fields",
            ["a.push(R{key:1/uzero(),code:a[3].code,ok:true})"],
            "1/uzero()",
            "zero divisor",
        ),
        (
            "fields2",
            ["a.push(R{key:a[4].key,code:5/zero(),ok:true})"],
            "a[4]",
            "index out of range",
        ),
        ("full-index", ["ADD", "a.push(a[2])"], "a[2]", "index out of range"),
        (
            "full-arg",
            ["ADD", "a.push(R{ok:true,key:1,code:8/zero()})"],
            "8/zero()",
            "zero divisor",
        ),
        (
            "shrink",
            ["ADD", "a[0].code=clear(&mut a)"],
            "a[0].code=clear",
            "index out of range",
        ),
        ("reuse", ["ADD", "a.remove(0)", "ADD", "set(&mut a)"], "", ""),
        ("bool", ["ADD", "a[0].ok=!a[0].ok", "if !a[0].ok {return 1}"], "", ""),
        (
            "copy",
            [
                "ADD",
                "var r=a[0]",
                "r=R{code:4,key:9,ok:true}",
                "if !r.ok || a[0].ok {return 1}",
            ],
            "",
            "",
        ),
    ):
        text = (
            prefix
            + "".join("    " + s + "\n" for s in lines).replace(
                "ADD", "a.push(R{ok:false,code:-2,key:1})"
            )
            + "    return 0\n}\n"
        )
        yield Case(label, text, 1, trap=(site(text, where), why) if why else None)
    for k in range(count):
        yield generated(
            198701 + k, LAYOUTS[k % len(LAYOUTS)], (1, 2, 4, 8)[(k // len(LAYOUTS)) % 4]
        )


def check_c(tmp, case, cc, sanitize):
    compiler = Compiler(case.source, compact=True)
    source = compiler.build(False)
    (name,) = compiler.records
    shape = records.Shape(compiler, name)
    ct = ctype(name)
    source += f"""
#include <stddef.h>
_Static_assert(sizeof({ct})=={shape.width}, "size");
_Static_assert(_Alignof({ct})=={shape.alignment}, "alignment");
"""
    for key, offset in shape.offset.items():
        source += f'_Static_assert(offsetof({ct}, f_{key})=={offset}, "{key}");\n'
    src = tmp / "ref.c"
    src.write_text(source)
    exe = tmp / "ref"
    build_c(cc, f"-DNOVA_CAP={case.capacity}", src, "-o", exe, san=sanitize)
    execute(exe, case)


def lower(case):
    return records.emit(checked_graphs(case.source), capacity=case.capacity)


if __name__ == "__main__":
    closed_check.run(
        cases,
        lower,
        ("compact", "compact"),
        {"compact": 8, "mixed": 16, "seq-198702": 3},
        check_c=check_c,
    )
