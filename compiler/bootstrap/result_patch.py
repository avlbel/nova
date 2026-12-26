"""Private B4 parser with function-result field targets."""

from pathlib import Path

import indexed_patch
import let_patch
from snapshot_patch import change


def program():
    source = let_patch.program()
    hook = "    indexed_locals(&stmts, &nodes, &targets, &mut local)"
    source = change(source, hook, hook + """
    result_locals(text, &tokens, &codes, &globals, &heads, &stmts, &nodes, &targets, &mut local)""")
    source = change(source, "if s.kind == 2 { local[s.at + 1] = 0 }",
                    "if s.kind == 1 || s.kind == 2 { local[s.at + 1] = 0 }")
    return source + Path(__file__).with_name("result_fields.nova").read_text()


def ordered(source):
    return indexed_patch.ordered(source, parser=program)
