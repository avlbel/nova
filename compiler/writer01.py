"""Recognize exclusive string outputs used only for append and count."""

from compact01 import nodes


def string_output(params, body, result, functions):
    outputs = [k for k, t in params.items() if t == "&mut Array<String>"]
    if len(outputs) != 1 or result not in ("void", "bool", "usize", "i32"):
        return None
    key = outputs[0]
    ast = list(nodes(body))
    allowed = set()
    appends = False
    for x in ast:
        # Keep the stack frames active and inaccessible through other paths.
        if x.op == "init" or (x.op == "unary" and x.args[0].startswith("&")):
            return None
        if x.op == "call" and x.args[0].op == "id":
            _, args, ret, _ = functions[x.args[0].args[0]]
            plain = {"String", "usize", "bool", "i32", "void"}
            if ret not in plain or any(t not in plain for t in args.values()):
                return None
        if x.op == "field":
            obj, member = x.args
            if obj.op == "id" and obj.args[0] == key:
                if member not in ("len", "push", "append_last"):
                    return None
                allowed.add(id(obj))
                appends |= member != "len"
    if not appends or not any(x.op in ("loop", "while") for x in ast):
        return None
    if any(x.op == "id" and x.args[0] == key and id(x) not in allowed for x in ast):
        return None
    return key
