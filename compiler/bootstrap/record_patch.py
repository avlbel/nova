"""Private record and single element copy extension after indexed_locals."""

from pathlib import Path

import indexed_patch
import method_patch
from snapshot_patch import change


def program():
    source = method_patch.program()
    hook = "    indexed_locals(&stmts, &nodes, &targets, &mut local)"
    source = change(source, hook, hook + """
    record_locals(text, &tokens, &codes, &globals, &stmts, &nodes, &targets, &mut local)""")
    source = change(source, """        let record = local[decl]
        local[s.at + 1] = record""", """        let record = local[decl]
        local[s.at + 1] = record
        if s.kind == 2 { local[s.at] = record }""")
    clear = "        if s.kind == 1 || s.kind == 2 { local[s.at + 2] = 0 }"
    start = source.index("fn receiver_lists(")
    stop = source.index("fn resolve_fields(", start)
    body = change(source[start:stop], clear, clear + """
        if s.kind == 2 { local[s.at] = 0 }""")
    return source[:start] + body + source[stop:] + Path(__file__).with_name("record_fields.nova").read_text()


def ordered(source):
    return indexed_patch.ordered(source, parser=program)
