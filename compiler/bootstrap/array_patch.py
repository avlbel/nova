"""Use the existing array-element slot and field pass for local constructors."""

from pathlib import Path

import indexed_patch
import value_patch
from snapshot_patch import change


def program():
    source = value_patch.program()
    hook = "    indexed_locals(&stmts, &nodes, &targets, &mut local)"
    source = change(source, hook, """    local_arrays(text, &tokens, &codes, &globals, &stmts, &nodes, &targets, &mut local)
""" + hook)
    clear = "        if s.kind == 1 || s.kind == 2 { local[s.at + 1] = 0 }"
    source = change(source, clear, clear + """
        if s.kind == 1 || s.kind == 2 { local[s.at + 2] = 0 }""")
    source = change(source, "if s.kind != 2 || s.ty != 0 || targets[s.at + 1] != s.at + 2",
                    "if s.kind != 1 && s.kind != 2 { continue }\n        if s.ty != 0 || targets[s.at + 1] != s.at + 2")
    source = change(source, "distinct let statements", "distinct let and var statements")
    source = change(source, """        // Only a parameter colon can carry an array element owner.
        // An ordinary local's name never occupies that position.""",
                    "        // Parameter colon or inferred array initializer's '='.")
    return source + Path(__file__).with_name("array_fields.nova").read_text()


def ordered(source):
    return indexed_patch.ordered(source, parser=program)
