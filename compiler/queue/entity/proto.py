"""Experimental, single-store source lowering for the queue study only."""
import re
import sys
from pathlib import Path


def lower(source, layout):
    if layout not in ("pool", "dense", "packed"):
        raise ValueError(layout)
    text = re.sub(r"//[^\n]*", "", source)
    if re.search(r"\bzz\w*|\bLink\s*<|\bPool\s*<", text):
        raise ValueError("reserved runtime syntax")
    match = re.search(r"\bentity\s+(\w+)\s*\{([^{}]*)\}", text)
    if not match:
        raise ValueError("expected entity")
    kind, body = match.groups()
    spec = [s.strip() for s in re.split(r"[,\n]", body) if s.strip()]
    fields = {}
    for field in spec:
        k, t = map(str.strip, field.split(":"))
        if k in fields or t not in ("usize", kind + "?"):
            raise ValueError(field)
        fields[k] = t
    if fields.get("key") != "usize":
        raise ValueError("expected key: usize")
    text = text[:match.start()] + text[match.end():]
    store = re.compile(r"var\s+(\w+)\s*=\s*Store<" + kind + r">\((\w+)\)")
    [(name, size)] = store.findall(text)
    dense = layout != "pool"
    ref = "zzHandle" if dense else f"Link<{kind}>"
    none = "zzNull()" if dense else ref + "()"
    types = {k: ref if t.endswith("?") else t for k, t in fields.items()}
    copy = ", ".join(f"{k}: item.{k}" for k in fields)
    zero = ", ".join(f"{k}: " + (none if t == ref else "0") for k, t in types.items())
    header = "struct " + kind + " { " + "\n".join(f"{k}: {t}" for k,t in types.items()) + " }\n"
    if dense:
        packed = layout == "packed"
        if packed:
            header += "struct zzHandle { zzBits: usize }\n"
            null = "zzHandle { zzBits: 0 }"
            key, generation = "(h.zzBits % 4294967296)", "(h.zzBits / 4294967296)"
            def handle(rev):
                return "zzHandle { zzBits: " + rev + " * 4294967296 + k }"
        else:
            header += "struct zzHandle { zzKey: usize\n zzRev: usize }\n"
            null = "zzHandle { zzKey: 0, zzRev: 0 }"
            key, generation = "h.zzKey", "h.zzRev"
            def handle(rev):
                return "zzHandle { zzKey: k, zzRev: " + rev + " }"
        header += f"""
struct zzCell {{ data: {kind}
 rev: usize
 live: bool }}
fn zzNull() -> zzHandle {{
    return {null}
}}
fn zzHas(h: zzHandle, cells: &Array<zzCell>) -> bool {{
    return {generation} != 0 && cells[{key}].live && cells[{key}].rev == {generation}
}}
fn zzFind(k: usize, cells: &Array<zzCell>) -> zzHandle {{
    if !cells[k].live {{ return zzNull() }}
    return {handle("cells[k].rev")}
}}
fn zzChecked(h: zzHandle, cells: &Array<zzCell>) -> usize {{
    if !zzHas(h, &cells) {{ return cells.len }}
    return {key}
}}
fn zzRead(h: zzHandle, cells: &Array<zzCell>) -> {kind} {{
    let k = zzChecked(h, cells)
    return cells[k].data
}}
fn zzCreate(v: {kind}, cells: &mut Array<zzCell>) -> zzHandle {{
    var k = v.key
    if cells[k].live {{ k = cells.len }}
    let rev = cells[k].rev + 1
    cells[k] = zzCell {{ data: v, rev: rev, live: true }}
    return {handle("rev")}
}}
fn zzDelete(h: zzHandle, cells: &mut Array<zzCell>) -> bool {{
    if !zzHas(h, &cells) {{ return false }}
    cells[{key}].live = false
    return true
}}
"""
        init = f"""var zzCells = Array<zzCell>()
    while zzCells.len < {size} {{
        zzCells.push(zzCell {{ data: {kind} {{ {zero} }}, rev: 0, live: false }})
    }}"""
    else:
        header += f"""
fn zzHas(h: {ref}, p: &Pool<{kind}>) -> bool {{
    return p.has(h)
}}
fn zzFind(k: usize, idx: &Array<{ref}>) -> {ref} {{
    return idx[k]
}}
fn zzRead(h: {ref}, p: &Pool<{kind}>) -> {kind} {{
    let item = p.get(h)
    return {kind} {{ {copy} }}
}}
fn zzCreate(v: {kind}, p: &mut Pool<{kind}>, idx: &mut Array<{ref}>) -> {ref} {{
    var k = v.key
    if p.has(idx[k]) {{ k = idx.len }}
    let h = p.insert(v)
    idx[k] = h
    return h
}}
fn zzDelete(h: {ref}, p: &mut Pool<{kind}>) -> bool {{
    return p.remove(h)
}}
"""
        init = f"""var zzPool = Pool<{kind}>()
    var zzIndex = Array<{ref}>()
    while zzIndex.len < {size} {{
        zzIndex.push({none})
    }}"""
    for k, t in types.items():
        if k == "key":
            continue
        if dense:
            header += f"""
fn zzSet_{k}(h: {ref}, x: {t}, cells: &mut Array<zzCell>) {{
    let j = zzChecked(h, &cells)
    cells[j].data.{k} = x
}}
"""
        else:
            header += f"""
fn zzSet_{k}(h: {ref}, x: {t}, p: &mut Pool<{kind}>) {{
    let item = p.get_mut(h)
    item.{k} = x
}}
"""
    text = store.sub(init, text)
    text = re.sub(r"\b" + kind + r"\?", ref, text)
    text = re.sub(r"\bnone\b", none, text)
    # Expand innermost calls first. Nova checks the resulting value types.
    pattern = re.compile(r"\b" + name + r"\.(\w+)\(")
    while True:
        matches = list(pattern.finditer(text))
        if not matches:
            break
        m = matches[-1]
        method = m.group(1)
        level = 1
        end = m.end()
        while level and end < len(text):
            level += (text[end] == "(") - (text[end] == ")")
            end += 1
        if level:
            raise ValueError("unclosed call")
        args = text[m.end():end-1]
        if method.startswith("set_") and method[4:] in types and method != "set_key":
            fn = "zzSet_" + method[4:]
        else:
            fn = {k: "zz" + k.title() for k in ("create","read","delete","has","find")}[method]
        mut = method not in ("read", "has", "find")
        extra = "&mut " if mut else "&"
        extra += "zzCells" if dense else "zzIndex" if method == "find" else "zzPool"
        if not dense and method == "create":
            extra += ", &mut zzIndex"
        text = text[:m.start()] + f"{fn}({args}, {extra})" + text[end:]
    return header + text


if __name__ == "__main__":
    print(lower(Path(sys.argv[1]).read_text(), sys.argv[2]))
