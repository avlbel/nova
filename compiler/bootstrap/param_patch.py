"""Private B4 assembly. Keep the existing per-owner field resolver unchanged."""

from pathlib import Path

import bind_check
import snapshot_patch
from snapshot_patch import change

HERE = Path(__file__).resolve().parent


def program():
    source = snapshot_patch.program()
    # Postorder binding already identifies call heads, including grouped ones.
    head = "            let head = nodes[work[depth].stop]"
    source = change(source, head, head + """
            if head.kind == 9 { targets[head.data] = head.data + 1 }""")
    end = """    }
    return state(0, tokens.len - 1)
}"""
    source = change(source, end, """    }
    receiver_lists(text, &tokens, &codes, &globals, &heads, &fields, &nodes, &mut targets, &mut local)
    resolve_fields(&codes, &heads, &fields, &mut targets, &mut local)
    return state(0, tokens.len - 1)
}""")
    shared = (HERE / "snapshot_fields.nova").read_text()
    anchor = "    var h: usize = 0"
    if shared.count(anchor) != 1:
        raise ValueError("review snapshot field resolver")
    resolver = """
fn resolve_fields(codes: &Array<usize>, heads: &Array<Header>, fields: &Array<Field>,
                  targets: &mut Array<usize>, local: &mut Array<usize>) {
""" + shared[shared.index(anchor):]
    return source + (HERE / "param_fields.nova").read_text() + resolver


def ordered(source):
    base = bind_check.program()
    if not source.startswith(base):
        raise ValueError("review ordered parser")
    return program() + source[len(base):]
