"""Extend the private result parser without changing the historical profiles."""

from pathlib import Path

import indexed_patch
import result_patch
from snapshot_patch import change


def program():
    source = result_patch.program()
    hook = "    indexed_locals(&stmts, &nodes, &targets, &mut local)"
    source = change(source, hook, """    value_locals(text, &tokens, &stmts, &nodes, &targets, &mut local)
""" + hook)
    return source + Path(__file__).with_name("value_fields.nova").read_text()


def ordered(source):
    return indexed_patch.ordered(source, parser=program)
