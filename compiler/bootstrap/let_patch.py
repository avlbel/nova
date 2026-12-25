"""Assemble the private parser with inferred element copies, without the test oracle."""

from pathlib import Path

import indexed_patch
from snapshot_patch import change


def program():
    source = indexed_patch.program()
    start = source.index("fn receiver_lists(")
    end = source.index("fn resolve_fields(", start)
    prefix, body, rest = source[:start], source[start:end], source[end:]
    prefix = change(prefix, "&heads, &fields, &nodes, &mut targets, &mut local)",
                    "&heads, &fields, &stmts, &nodes, &mut targets, &mut local)")
    body = change(body, "nodes: &Array<Expr>", "stmts: &Array<Stmt>, nodes: &Array<Expr>")
    body = change(body, "    var i: usize = 1", """    indexed_locals(&stmts, &nodes, &targets, &mut local)
    var i: usize = 1""")
    body = change(body, "    var j: usize = 0", """    var k: usize = 0
    while k < stmts.len {
        let s = stmts[k]
        if s.kind == 2 { local[s.at + 1] = 0 }
        k = k + 1
    }
    var j: usize = 0""")
    return prefix + body + rest + Path(__file__).with_name("let_fields.nova").read_text()


def ordered(source):
    return indexed_patch.ordered(source, parser=program)
