"""Paired Nova sources, including two patches for the same invoice request."""

STABLE = "fn stable() -> usize { return 41 }\n"
ITEM = "struct Item { x: i32 }\n"
BILL = """fn rate(n: usize) -> usize {
    if n < 10 { return 5 }
    return 0
}
fn invoice(n: usize) -> usize { return n + rate(n) }
fn quote(n: usize) -> usize { return invoice(n) }
fn refund(n: usize) -> usize { return rate(n) }
fn prepaid() -> usize { return rate(100) }
"""
STORE = """entity Task {
    key: usize
    id: usize
    parent: Task?
}
"""
BORROW = ITEM + """fn leaf() -> i32 {
    var a = Array<Item>()
    a.push(Item { x: 42 })
    let r = &a[0]
    let y = r.x
    a.remove(0)
    return y
}
fn relay() -> i32 { return leaf() }
"""


def chain(body, params="n: usize", args="n", ret="usize", prefix=""):
    return prefix + f"""fn leaf({params}) -> {ret} {{
    {body}
}}
fn relay({params}) -> {ret} {{ return leaf({args}) }}
fn top({params}) -> {ret} {{ return relay({args}) }}
"""


def examples():
    # stable is deliberately first, even when validation fails in a later function.
    pairs = {}

    def add(key, before, a, b):
        assert before.count(a) == 1
        pairs[key] = (STABLE + before, STABLE + before.replace(a, b))

    add("tariff", BILL, "return 5", "return 7")
    add("invoice", BILL, "return n + rate(n)", "if n < 10 { return n + 7 }\n    return n")
    for name, expr, ret in (("read", "a.x", "i32"), ("origin", "a", "&Item")):
        add(name, chain("return "+expr, "a: &Item, b: &Item", "a, b", ret, ITEM),
            "return "+expr+"\n", "return b"+expr[1:]+"\n")
    add("write", chain("return a.len", "a: &mut Array<usize>", "a"), "return a.len",
        "a[0] = 9\n    return a.len")
    add("overflow", chain("return n"), "return n\n", "return n + 1\n")
    x, y = "let x = n + 1", "let y = 10 / d"
    add("priority", chain(x+"\n    "+y+"\n    return y", "n: usize, d: usize", "n, d"),
        x+"\n    "+y, y+"\n    "+x)
    add("capacity", chain("var a = Array<usize>()\n    a.push(n)\n    return n"),
        "a.push(n)", "a.push(n)\n    a.push(n)")
    add("layout", chain("""var tasks = Store<Task>(2)
    let h = tasks.create(Task { key: 1, id: 1, parent: none })
    return tasks.read(h).key""", "", "", prefix=STORE), "id: 1", "id: 0")
    add("rename", chain("return n"), "fn leaf(n: usize) -> usize {\n    return n",
        "fn leaf(value: usize) -> usize {\n    return value")
    add("neutral", chain("return n"), "return n\n", "return n + 0\n")
    add("comment", pairs["capacity"][0][len(STABLE):], "var a =", "// Same owner\n    var a =")
    add("unknown", chain("return n"), "return n\n", "return external(n)\n")
    add("borrow", BORROW, "let y = r.x\n    a.remove(0)", "a.remove(0)\n    let y = r.x")
    add("escape", ITEM + "fn leaf(x: &Item) -> &Item { return x }\n", "return x",
        "let y = Item { x: 2 }\n    return &y")
    add("syntax", chain("return n"), "return n\n", "return @\n")
    return pairs
