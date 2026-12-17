"""Generate identical small-array workloads with explicit, simultaneous owners."""

CASES = {"one": 1, "six": 6, "twenty": 20, "branches": 6, "nested": 6, "shared": 6}


def nova(case):
    k = CASES[case]
    xs = range(k)
    decl = "\n".join(f"var a{j} = Array<i32>()" for j in xs)
    reads = " + ".join(f"a{j}[i]" for j in xs)
    reverse = f"""var i: usize = xs.len
while i > 0 {{
    i = i - 1
    total = total + {reads}
}}"""

    def block(sign):
        pushes = "\n".join(f"a{j}.push(x {sign} {j + 1})" for j in xs)
        return f"""{decl}
var p: usize = 0
while p < xs.len {{
    let x = xs[p]
    {pushes}
    p = p + 1
}}
{reverse}"""

    helpers = ""
    if case == "shared":
        helpers = """fn make(xs: &Array<i32>, d: i32) -> Array<i32> {
    var a = Array<i32>()
    var p: usize = 0
    while p < xs.len {
        a.push(xs[p] + d)
        p = p + 1
    }
    return a
}
"""
        calls = "\n".join(f"let a{j} = make(&xs, {j + 1})" for j in xs)
        work = calls + "\n" + reverse
    elif case == "branches":
        work = f"""var turn: i32 = 0
while turn < 8 {{
    if turn % 2 == 0 {{
        {block("+")}
    }} else {{
        {block("-")}
    }}
    turn = turn + 1
}}"""
    elif case == "nested":
        helpers = f"""fn inner(xs: &Array<i32>) -> i32 {{
    var total: i32 = 0
    {block("+")}
    return total
}}
"""
        work = """var outer = Array<i32>()
var p: usize = 0
while p < xs.len {
    outer.push(xs[p])
    p = p + 1
}
var turn: i32 = 0
while turn < 8 {
    total = total + inner(&outer)
    turn = turn + 1
}"""
    else:
        work = block("+")
    return (
        helpers
        + f"""fn kernel(xs: &Array<i32>) -> i32 {{
var total: i32 = 0
{work}
return total
}}

fn main() -> i32 {{
    var input = Array<i32>()
    input.push(5)
    return kernel(&input)
}}
"""
    )


def goose(case):
    k = CASES[case]
    js = range(k)
    decl = "\n".join(f"var a{j}: i32[>..] = [];" for j in js)
    reads = " + ".join(f"a{j}[i]" for j in js)
    reverse = f"""var i: i64 = xs.len;
while i > 0 {{
    i -= 1;
    total += {reads};
}}"""

    def block(sign):
        pushes = "\n".join(f"a{j}.push(x {sign} {j + 1});" for j in js)
        return f"""{decl}
for x in xs {{
    {pushes}
}}
{reverse}"""

    helpers = ""
    if case == "branches":
        work = f"""for turn in 8 {{
    if turn % 2 == 0 {{
        {block("+")}
    }} else {{
        {block("-")}
    }}
}}"""
    elif case == "shared":
        helpers = """fn make(xs: const i32[:], d: i32) -> i32[>..] {
    var a: i32[>..] = [];
    for x in xs { a.push(x + d); }
    return a;
}
"""
        work = "\n".join(f"var a{j} = make(xs, {j + 1});" for j in js) + "\n" + reverse
    elif case == "nested":
        helpers = f"""fn inner(xs: const i32[:]) -> i32 {{
    var total: i32 = 0;
    {block("+")}
    return total;
}}
"""
        work = """var outer: i32[>..] = [];
for x in xs { outer.push(x); }
for turn in 8 { total += inner(outer); }"""
    else:
        work = block("+")
    return (
        helpers
        + f"""export fn compute(xs: const i32[:]) -> i32 {{
var total: i32 = 0;
{work}
return total;
}}
fn main() {{}}
"""
    )
