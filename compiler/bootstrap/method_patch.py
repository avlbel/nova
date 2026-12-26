"""Install container method inference before the array slot is used."""

from pathlib import Path

import array_patch
import indexed_patch
from snapshot_patch import change


def program():
    source = array_patch.program()
    start = source.index("fn receiver_lists(")
    hook = "    var h: usize = 0"
    stop = source.index("fn resolve_fields(", start)
    body = change(source[start:stop], hook, """    method_locals(text, &tokens, &codes, &globals, &heads, &fields,
                  &stmts, &nodes, &targets, &mut local)
""" + hook)
    return source[:start] + body + source[stop:] + Path(__file__).with_name("method_fields.nova").read_text()


def ordered(source):
    return indexed_patch.ordered(source, parser=program)
