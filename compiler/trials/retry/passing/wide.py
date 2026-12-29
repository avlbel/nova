"""One step, two graph levels, arbitrary nested record updates and record width."""


def module(width, calls):
    assert width >= 3 and calls >= 1
    fields = "\n".join(f"    f{i}: usize" for i in range(width))
    expr = "x"
    for _ in range(calls):
        expr = f"g({expr}, x.f0 + d)"
    return f"""struct R {{
{fields}
}}
fn g(x: R, d: usize) -> R {{
    var y = x
    y.f0 = y.f0 + d
    return y
}}
fn step(x: R, d: usize) -> R {{
    return {expr}
}}
fn run(input: R, n: usize) -> R {{
    var state = input
    var i: usize = 0
    while i < n {{
        state = step(state, i)
        i = i + 1
    }}
    return state
}}
"""


def probe(width, calls, level):
    from passing import emit
    code, selection = emit(module(width, calls), "run", levels=level,
                           snapshot_words=width*calls)
    row = selection["run"]["step"]
    copies = code.count("S_R copy")
    assert copies == row["copies"]
    return (width, calls, level, row["depth"], row["expanded"], row["lines"],
            copies, copies*width*8)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    print("width calls level depth expanded lines copies declared_bytes_lp64")
    for w,n in ((3,21),(128,21),(512,21),(1024,25),(128,61)):
        for level in (0,1):
            print(*probe(w,n,level))
