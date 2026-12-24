"""B4 consumes its own B3 tree. No token indices are sent to the library."""

import json
import subprocess as sp
import sys
from unittest import TestCase

from test_bootstrap_expr01 import LIB, client_test
from test_bootstrap_program01 import PROGRAM

BIND = (*PROGRAM, "bind")


class Binding(TestCase):
    def test_reference(self):
        for command in ("bind_check.py", "bind_use.py"):
            with self.subTest(command=command):
                run = sp.run(
                    [sys.executable, "-S", LIB / command, "--smoke"],
                    text=True,
                    capture_output=True,
                    timeout=180,
                )
                self.assertEqual(run.returncode, 0, run.stderr)

    def test_conditional_scopes(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "guard_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("before 6 status 24", run.stdout)
        self.assertIn("after 6 status 0", run.stdout)
        self.assertIn("directed 24", run.stdout)
        self.assertIn("outside 12", run.stdout)
        self.assertIn("consumer controls 3", run.stdout)

    def test_snapshot_types(self):
        result = sp.run(
            [sys.executable, "-S", LIB / "snapshot_check.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("prior 0/10", result.stdout)
        self.assertIn("facts 10/10", result.stdout)
        self.assertIn("outside 12", result.stdout)
        self.assertIn("controls 3", result.stdout)

    def test_snapshot_install(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "snapshot_cli.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("facts Job Task controls 2", run.stdout)
        self.assertIn("accepted 6", run.stdout)
        self.assertIn("outside 12", run.stdout)

    def test_conditional_install(self):
        run = sp.run(
            [sys.executable, "-S", LIB / "guard_cli.py", "--smoke"],
            text=True,
            capture_output=True,
            timeout=180,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("accepted 6", run.stdout)
        self.assertIn("rejected 12", run.stdout)

    def test_own_source(self):
        source = "".join((LIB / (name + ".nova")).read_text() for name in BIND)
        client = r"""
fn probe(text: String, sample: bool) -> i32 {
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
    let parse = parse_file(text, &tokens, &codes, &mut heads, &mut fields,
                           &mut slots, &mut local, &mut stmts, &mut nodes,
                           &mut stack, budget, cap)
    if parse.status != 0 { return 3 }
    var targets = Array<usize>()
    var work = Array<Active>()
    let small = bind_names(text, &tokens, &codes, &heads, &fields, &slots, &mut local,
                           &stmts, &nodes, &mut targets, &mut work, n - 1, n)
    if small.status != 9 || targets.len != 0 { return 4 }
    let s = bind_names(text, &tokens, &codes, &heads, &fields, &slots, &mut local,
                       &stmts, &nodes, &mut targets, &mut work, n, n)
    if s.status != 0 || targets.len != n { return 5 }
    if sample {
        if targets[3] != 4 || targets[14] != 4 || targets[27] != 4 { return 6 }
        if targets[12] != 13 || targets[18] != 19 || targets[20] != 0 { return 7 }
        if targets[25] != 2 || targets[23] != 24 { return 8 }
    } else {
        var i: usize = 0
        var uses: usize = 0
        while i < nodes.len {
            if nodes[i].kind == 4 {
                let name = nodes[i].at
                let link = targets[name]
                if link == 0 || link > n { return 9 }
                if codes[name] != codes[link - 1] { return 10 }
                uses = uses + 1
            }
            i = i + 1
        }
        if uses < 1000 { return 11 }
    }
    if bind_names(text, &tokens, &codes, &heads, &fields, &slots, &mut local,
                  &stmts, &nodes, &mut targets, &mut work, n, n).status != 9 { return 12 }
    return 0
}

fn main() -> i32 {
    let sample = "fn f(x:usize){if true {let z = x}\nlet z = z\nlet v = f(x) }"
    let failure = probe(sample, true)
    if failure != 0 { return failure }
    return probe(SOURCE, false)
}
"""
        client_test(
            self, BIND, client.replace("SOURCE", json.dumps(source, ensure_ascii=False))
        )
