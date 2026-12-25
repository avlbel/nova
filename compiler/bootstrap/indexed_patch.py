"""Private array extension. Keep the parameter pass reproducible as the control."""

from pathlib import Path

import bind_check
import param_patch
from snapshot_patch import change


def program():
    source = param_patch.program()
    call = """        if x.kind == 11 {
            let head = nodes[work[depth].stop]"""
    source = change(source, call, """        if x.kind == 10 && i + 1 < end && nodes[i + 1].kind == 9 {
            let base = nodes[work[depth].stop]
            if base.kind == 4 { targets[nodes[i + 1].data] = targets[base.at] }
        }
""" + call)
    owner = "            local[param.name] = record"
    source = change(source, owner, owner + """
            local[param.name + 1] = array_record(text, &tokens, &codes, &globals, param)""")
    clear = "        local[fields[j].name] = 0"
    source = change(source, clear, clear + """
        local[fields[j].name + 1] = 0""")
    start = source.index("        // bind_expr marks a field")
    stop = source.index("        let prev = targets[record - 1]", start)
    source = change(source, source[start:stop], """        let record = field_owner(text, &tokens, field, recv, &targets, &local)
        targets[field.data] = 0
        if record == 0 { continue }
""")
    return source + Path(__file__).with_name("indexed_fields.nova").read_text()


def ordered(source, *, parser=program):
    base = bind_check.program()
    if not source.startswith(base):
        raise ValueError("review ordered parser")
    return parser() + source[len(base):]
