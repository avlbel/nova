"""Programs and independent states for a bounded root stack."""

from dataclasses import dataclass
from pathlib import Path
from random import Random

HERE = Path(__file__).parent
EXAMPLE = (HERE / "owner.nova").read_text()
LIVE = (HERE / "write.nova").read_text() + (HERE / "write_live.nova").read_text()
TOP = 2**64 - 1


@dataclass(frozen=True)
class Case:
    label: str
    source: str
    capacity: int
    result: int = 0
    trap: tuple | None = None


def program(body, ret=0):
    return (
        "fn main()->i32{\n    var a=Array<usize>()\n"
        + "".join("    " + s + "\n" for s in body)
        + f"    return {ret}\n}}\n"
    )


def generated(seed, capacity, steps=24):
    rng = Random(seed)
    xs = []
    body = []
    for _ in range(steps):
        if not xs:
            op = "push"
        else:
            op = rng.choice(
                (["push"] * 4 if len(xs) < capacity else [])
                + ["assign", "truncate", "remove"]
            )
        value = rng.choice([0, 1, 255, 256, TOP, rng.getrandbits(64)])
        if op == "push":
            xs.append(value)
            body.append(f"a.push({value})")
        elif op == "truncate":
            n = rng.randrange(len(xs) + 1)
            del xs[n:]
            body.append(f"a.truncate({n})")
        else:
            i = rng.randrange(len(xs))
            if op == "assign":
                xs[i] = value
                body.append(f"a[{i}]={value}")
            else:
                del xs[i]
                body.append(f"a.remove({i})")
        conditions = [f"a.len!={len(xs)}"] + [f"a[{i}]!={x}" for i, x in enumerate(xs)]
        body.append("if " + " || ".join(conditions) + " { return 81 }")
    return Case(f"random-{seed}", program(body), capacity)


def cases():
    for src, label, sites in (
        (EXAMPLE, "example", ("19:5", "20:5")),
        (LIVE, "live", ("57:5", "60:5")),
    ):
        for cap in (1, 2, 3, 4):
            trap = (sites[cap - 1], "stack capacity") if cap < 3 else None
            yield Case(f"{label}-{cap}", src, cap, trap=trap)
    yield Case("empty", program(["if a.len!=0 {return 1}", "a.truncate(0)"]), 1)
    yield Case("early", program(["a.push(3)", "if a[0]==3 { return 17 }"], 2), 1, 17)
    yield Case(
        "returned",
        """fn answer(a:&Array<usize>)->i32 {
    if a[0]==42 { return 23 }
    return 22
}
fn main()->i32{
    var a=Array<usize>()
    a.push(42)
    return answer(&a)
}
""",
        1,
        23,
    )
    yield Case(
        "reuse",
        program(
            [
                "a.push(9)",
                "a.remove(0)",
                "a.push(8)",
                "a.truncate(0)",
                "a.push(7)",
                "if a[0]!=7 {return 3}",
            ]
        ),
        1,
    )
    yield Case(
        "overlap",
        program(
            [
                "a.push(1)",
                "a.push(2)",
                "a.push(3)",
                "a.push(4)",
                "a.remove(0)",
                "a.remove(1)",
                "a.remove(1)",
                "if a.len!=1 || a[0]!=2 {return 4}",
            ]
        ),
        4,
    )
    yield Case(
        "loop",
        program(
            [
                "var i:usize=0",
                "while i<128 {\n        a.push(i)\n        i=i+1\n    }",
                "while a.len>1 { a.remove(0) }",
                "if a[0]!=127 {return 5}",
            ]
        ),
        128,
    )
    yield Case(
        "loop-early",
        program(
            [
                "while a.len<2 {\n        a.push(1)\n        if a.len==2 {return 18}\n    }"
            ]
        ),
        2,
        18,
    )
    yield Case(
        "zero-filled",
        program(["a.push(0)", "a.push(a[0])", "a[a.len-1]=9", "if a[1]!=9 {return 6}"]),
        2,
    )
    for name, prefix, last, why, col in (
        ("capacity", ["a.push(1)"], "a.push(2)", "stack capacity", 5),
        ("empty-read", [], "a.push(a[0])", "index out of range", 12),
        ("empty-remove", [], "a.remove(0)", "remove", 5),
        ("empty-truncate", [], "a.truncate(1)", "truncate", 5),
        ("last-remove", ["a.push(2)"], "a.remove(a.len)", "remove", 5),
        ("long-truncate", ["a.push(2)"], "a.truncate(2)", "truncate", 5),
        (
            "read-after-truncate",
            ["a.push(7)", "a.truncate(0)"],
            "a.push(a[0])",
            "index out of range",
            12,
        ),
        ("read-before-full", ["a.push(11)"], "a.push(a[1])", "index out of range", 12),
        ("overflow-before-full", [f"a.push({TOP})"], "a.push(a[0]+1)", "overflow", 12),
        ("zero-before-full", ["a.push(0)"], "a.push(1/a[0])", "zero divisor", 12),
        ("bad-both", ["a.push(9)"], "a[1]=a[3]", "index out of range", 10),
        (
            "write-after-remove",
            ["a.push(9)", "a.remove(0)"],
            "a[0]=1",
            "index out of range",
            5,
        ),
        ("remove-operand", ["a.push(9)"], "a.remove(a[2])", "index out of range", 14),
        (
            "truncate-operand",
            ["a.push(9)"],
            "a.truncate(a[2])",
            "index out of range",
            16,
        ),
    ):
        yield Case(
            name, program(prefix + [last]), 1, trap=(f"{3 + len(prefix)}:{col}", why)
        )
    for k in range(16):
        yield generated(201321 + k, (1, 2, 4, 8)[k % 4])
