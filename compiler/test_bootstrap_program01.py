"""B3. A Nova-only client parses the actual source of its own library."""

import json
import subprocess as sp
import sys
from unittest import TestCase

from syntax01 import Parser
from test_bootstrap_expr01 import LIB, client_test

PROGRAM = ("lexer", "names", "fields", "headers", "literals", "expr", "program")


class Program(TestCase):
    def test_comparison_uses_installed_decoder(self):
        code = """
import sys, tempfile
from pathlib import Path
import tree_compare
import materialize
with tempfile.TemporaryDirectory() as work:
    folder = Path(work)
    installed = folder / 'materialize.py'
    installed.write_text('def restore(): return 42\\ncanonical = None\\n')
    adapter = folder / 'tree_adapter.py'
    adapter.write_text('from materialize import restore, canonical\\n')
    assert tree_compare.installed_adapter(folder).restore() == 42
    assert sys.modules['materialize'] is materialize
    adapter.write_text("raise ValueError('broken adapter')")
    try:
        tree_compare.installed_adapter(folder)
    except ValueError:
        pass
    else:
        raise AssertionError('missing failure')
    assert sys.modules['materialize'] is materialize
"""
        sp.run([sys.executable, "-S", "-c", code], cwd=LIB, check=True, timeout=30)

    def test_installation_gate(self):
        code = """
from whole_summary import installation_gate

docs = ("early", "bad4096", "program", "emit", "small")
data = {}
for stage in ("hot", "cli"):
    for order in ("ab", "ba"):
        for doc in docs:
            for suffix in ("", "-clang"):
                for key in ("places", "classic"):
                    t = 0.95 if key == "places" else 1.0
                    data[stage, order, doc, key + suffix] = [(t, 0, 0, 100)] * 32
assert installation_gate(data, docs)
k = ("hot", "ba", "emit", "places-clang")
for t, peak in ((0.95000001, 100), (0.95, 101)):
    data[k] = [(t, 0, 0, peak)] * 32
    assert not installation_gate(data, docs)
data[k] = [(0.95, 0, 0, 100)] * 32
for doc in ("early", "bad4096", "small"):
    for order in ("ab", "ba"):
        data["cli", order, doc, "places"] = [(1.1000001, 0, 0, 100)] * 32
        assert installation_gate(data, docs) == (doc != "small" or order == "ab")
"""
        sp.run([sys.executable, "-S", "-c", code], cwd=LIB, check=True,
               stdout=sp.DEVNULL, timeout=30)

    def test_reference(self):
        p = sp.run(
            [sys.executable, "-S", LIB / "program_check.py", "--smoke"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_own_source(self):
        source = "".join((LIB / (name + ".nova")).read_text() for name in PROGRAM)
        p = Parser(source).parse()
        client = r"""
fn check_source(text: String, want: usize, count: usize) -> i32 {
    var tokens = Array<Token>()
    if !scan(text, &mut tokens, text.byte_len + 2) { return 1 }
    let n = tokens.len
    var codes = Array<usize>()
    var slots = Array<usize>()
    if !index_names(text, &tokens, &mut codes, &mut slots, n, n) { return 2 }
    var local = Array<usize>()
    var heads = Array<Header>()
    var fields = Array<Field>()
    var stmts = Array<Stmt>()
    var nodes = Array<Expr>()
    var stack = Array<Pending>()
    let budget = Budget { headers: n, fields: n, space: n }
    let cap = BodyBudget { statements: n, nodes: n, levels: n }
    let s = parse_file(text, &tokens, &codes, &mut heads, &mut fields,
                       &mut slots, &mut local, &mut stmts, &mut nodes,
                       &mut stack, budget, cap)
    if s.status != want { return 3 }
    if want == 0 {
        if s.at + 1 != n || heads.len != count { return 4 }
        if stmts.len == 0 || nodes.len == 0 { return 5 }
        if parse_file(text, &tokens, &codes, &mut heads, &mut fields,
                      &mut slots, &mut local, &mut stmts, &mut nodes,
                      &mut stack, budget, cap).status != 9 { return 6 }
    }
    return 0
}

fn main() -> i32 {
    if check_source("fn f(){ a? }\nfn f(bad", 23, 0) != 0 { return 7 }
    if check_source("fn f(){ return a? }\nfn f(bad", 6, 0) != 0 { return 8 }
    if check_source("fn g(){ let x:Array<i32>=Array<i32>() }", 0, 1) != 0 { return 9 }
    return check_source(SOURCE, 0, COUNT)
}
"""
        client_test(
            self,
            PROGRAM,
            client.replace("COUNT", str(len(p.functions) + len(p.records))).replace(
                "SOURCE", json.dumps(source, ensure_ascii=False)
            ),
        )
