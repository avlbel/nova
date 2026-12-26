"""Schedule result types before the existing one-hop copy pass."""

from pathlib import Path

import indexed_patch
import record_patch
from snapshot_patch import change


def program():
    source = record_patch.program()
    records = "    record_locals(text, &tokens, &codes, &globals, &stmts, &nodes, &targets, &mut local)"
    results = "    result_locals(text, &tokens, &codes, &globals, &heads, &stmts, &nodes, &targets, &mut local)"
    source = change(source, records + "\n" + results, results + "\n" + records)
    source = change(source, "// The temporary mark on 'let' is only set for a direct indexed element.",
                    "// The mark on 'let' also accepts direct record literals and call results.")
    start = source.index("fn record_locals(")
    hook = "        if init.kind == 4 {"
    body = change(source[start:], hook, """        if s.kind == 2 && local[s.at + 1] != 0 && direct_source(&nodes, s.one - 1) {
            local[s.at] = local[s.at + 1]
        }
""" + hook)
    return source[:start] + body + Path(__file__).with_name("direct_fields.nova").read_text()


def ordered(source):
    return indexed_patch.ordered(source, parser=program)
