"""Format-independent flow tests and differential checks of both readers."""

import csv
import io
import os
import struct
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from demand01 import Op, Provider, solve, specialize
from nova01 import Error
from versus_c.demand.readers import compile_app

SOURCE = """struct Item {
    id: usize
    price: usize
    stock: usize
}
fn produce(out: &mut Array<Item>) {
    out.push(Item { id: 7, price: 8, stock: 9 })
}
fn price(input: &Array<Item>) -> usize {
    let a = input[0]
    return a.price
}
fn relay(xs: &Array<Item>) -> usize {
    return price(&xs)
}
"""


def app(body, name="mainQuery", ret="usize"):
    return f"""fn {name}() -> {ret} {{
    var rows = Array<Item>()
    produce(&mut rows)
    {body}
}}
"""


def emit(symbol, fields):
    members = ", ".join(
        f"{key}: {i if key in fields else 0}"
        for i, key in enumerate(("id", "price", "stock"), 7)
    )
    return f"""fn {symbol}(out: &mut Array<Item>) {{
    out.push(Item {{ {members} }})
}}
"""


def sites(code, provider=emit, **options):
    _, trace = specialize(
        SOURCE + code, {"produce": Provider("Item", provider)}, **options
    )
    return trace["sites"]


class Demand(unittest.TestCase):
    def test_summary_union_and_budget(self):
        queries = (
            app("return relay(&rows)")
            + app("return rows[0].price", "same")
            + app("return rows[0].id + relay(&rows)", "both")
        )
        a, b, c = sites(queries)
        self.assertEqual(a["fields"], ["price"])
        self.assertEqual(a["target"], b["target"])
        self.assertEqual(c["fields"], ["id", "price"])
        self.assertNotEqual(c["target"], a["target"])
        self.assertEqual(sites(queries, budget=1)[2]["target"], "produce")
        self.assertEqual(sites(queries, lambda *_: None)[0]["target"], "produce")

    def test_dead_data_and_flow(self):
        self.assertEqual(sites(app("return rows.len"))[0]["fields"], [])
        source = app("""var keep = Array<Item>()
    let row = rows[0]
    if row.stock > 0 { keep.push(row) }
    return relay(&keep)""")
        self.assertEqual(sites(source)[0]["fields"], ["price", "stock"])
        # First use precedes the append in a loop. Demand must reach a fixed point.
        cyclic = [
            Op("append", "a", 0, 1),
            Op("append", "b", 1, 0),
            Op("read", "c", 1, fields=("id",)),
        ]
        self.assertEqual(solve(cyclic)[0], {"id"})

    def test_escapes(self):
        for case in (
            app("return rows", ret="Array<Item>"),
            app("return rows[0]", ret="Item"),
            app("let alias = &rows\nreturn alias[0].id"),
            app("var row = rows[0]\nreturn row.stock"),
            app("rows.truncate(0)\nreturn rows.len"),
        ):
            self.assertEqual(sites(case)[0]["target"], "produce")

    def test_provider_validation(self):
        case = app("return relay(&rows)")
        with self.assertRaises(ValueError):
            sites(case, lambda name, _: f"fn {name}() {{}}")
        with self.assertRaises(Error):
            sites(case, lambda name, _: f"fn {name}(out: &mut Array<Item>) {{ bad() }}")
        with self.assertRaises(Error):
            sites(app("return rows[0].missing"))


DRIVER = r"""
int main(void) {
    uint32_t n;
    while (fread(&n,4,1,stdin)) {
        uint8_t *input = malloc((size_t)n+1);
        if (!input || fread(input,1,n,stdin)!=n) abort();
        for (int q=0; q<2; ++q) {
            size_t out[33]={0};
            Array_0_usize totals={.data=out+1,.len=32};
            out[0]=(q ? fn_daily : fn_query)((NString){input,n},&totals);
            if (fwrite(out,8,33,stdout)!=33) abort();
        }
        free(input);
    }
}
"""


def run(code, inputs, flags):
    data = b"".join(struct.pack("=I", len(x)) + x for x in inputs)
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "app"
        sp.run(
            ["cc", "-O3", "-march=native", *flags, "-x", "c", "-", "-o", path],
            check=True,
            input=code + DRIVER,
            text=True,
        )
        r = sp.run([path], input=data, capture_output=True, check=False, timeout=15)
        return r.returncode, r.stdout, r.stderr


def line(**fields):
    row = [""] * 20
    for i, x in zip((1, 2, 3, 4, 11, 16, 17, 18), (2013, 2, 3, 445, 536, 1200, 5, 45)):
        row[i] = str(x)
    for k, v in fields.items():
        row[int(k[1:])] = v
    s = io.StringIO(newline="")
    csv.writer(s).writerow(row)
    return s.getvalue().encode()


class Readers(unittest.TestCase):
    compile_reader = staticmethod(compile_app)

    def compare(self, fmt, inputs, flags=(), trap=False):
        if os.getenv("LANE_SANITIZE"):
            flags = (
                *flags,
                "-fsanitize=address,undefined",
                "-fno-sanitize-recover=all",
                "-no-pie",
            )
        full, auto, trace = self.compile_reader(fmt)
        self.assertEqual(
            [x["fields"] for x in trace["sites"]],
            [["hour", "miles"], ["day", "miles", "number"]],
        )
        base = run(full, inputs, flags)
        fast = run(auto, inputs, flags)
        self.assertEqual(base, fast)
        if trap:
            self.assertLess(base[0], 0)
            self.assertIn(b"Nova trap", base[2])
        else:
            self.assertEqual((base[0], base[2]), (0, b""))
            words = [x[0] for x in struct.iter_unpack("=Q", base[1])]
            self.assertEqual(len(words), 66 * len(inputs))
            self.assertEqual(words[6], 1200)
            self.assertEqual(words[37], 1200)
            return words

    def test_csv(self):
        cases = [
            line(),
            b"",
            line(c4=""),
            line(c12='a,b"\nМосква'),
            line() + line(c10="quoted,field"),
            line(c17="24"),
            line(c16="bad"),
            line(c12="🌿"),
            line().rstrip(),
            line() + b'"broken',
            b"short",
            b"bad," * 26,
            line(c12="x" * 4194304),
        ]
        words = self.compare("csv", cases)
        self.assertEqual(
            [words[i * 66] for i in range(len(cases))],
            [1, 1, 1, 1, 1, 0, 0, 1, 1, 0, 0, 0, 1],
        )

    def test_fixed(self):
        first = b"0000102013000020000300536012000000500045"
        invalid = first[:30] + b"00099" + first[35:]
        self.compare(
            "fixed",
            [
                first,
                b"",
                first * 45,
                first[:-1],
                invalid,
                b"00002" + first[5:],
                first[:5] + "🌿x".encode() + first[10:],
            ],
        )

    def test_capacity_and_bounds(self):
        self.compare("csv", [line()], ("-DNOVA_CAP=5",), trap=True)
        self.compare("csv", [line(c3="50")], trap=True)
