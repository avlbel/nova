"""Experimental backend restricted to the two audited local Store kernels."""
import hashlib
from pathlib import Path
import re
import tempfile

import compare
import intervals
from birth_proof import prove

# Re-audit the monotone birth proof before admitting any changed program.
DIGEST = dict(world="3cb396ff96be34f1b170b0242eb4fc6d362042e105ca535940f5326618818045",
              cache="d1589151a7d8c3fa25433486010a1cefa32fd0cf2980f12cdc02ea70f9ee0ad4")
FIELDS = dict(world=["leader"], cache=["prev", "next"])
MODES = ("c", "nova", "birth", "bits48", "bits40")


def change(code, old, new):
    if code.count(old) != 1:
        raise ValueError(old)
    return code.replace(old, new)


def build(kind, mode):
    if mode == "c":
        return intervals.source(kind, mode)
    text = (compare.ROOT / "generalization" / (kind + ".nova")).read_bytes()
    if hashlib.sha256(text).hexdigest() != DIGEST[kind] or mode not in MODES:
        raise ValueError("unverified kernel or mode")
    code = intervals.build(kind, "nova", birth=False)
    if mode == "nova":
        return code
    if prove(text.decode()) != "n":
        raise ValueError("unproven birth order")
    # In these loops exactly one syntactic birth, id = i+1, immutable,
    # no jumps bypass i++, and no escaping handles. No generation can wrap.
    head, tail = code.split("NOVA_STORE_INLINE bool has_Local_")
    head = change(head, "struct { uint32_t f_id, generation; ", "struct { uint32_t f_id; ")
    tail = change(tail, "s->data[h.slot].value.generation == h.generation",
                  "s->data[h.slot].value.f_id == h.generation")
    tail = change(tail, '    check(slot->value.generation < UINT32_MAX, "store generation exhausted", site);\n', '')
    tail = change(tail, "++slot->value.generation", "slot->value.f_id")
    tail = change(tail, "slot->value.generation", "slot->value.f_id")
    code = head + "NOVA_STORE_INLINE bool has_Local_" + tail
    if mode == "birth":
        return code

    # Narrow persistent links only. Snapshot and temporary handles stay wide.
    small = mode == "bits40"
    count = 65536 if kind == "world" else 32768
    top = "16777215" if small else "UINT32_MAX"
    code = change(code, "if (!(v_n <= UINT32_MAX))",
                  f"if (!(v_n <= {top} && v_width <= {count}))")
    keys = FIELDS[kind]
    lanes = "".join(f"uint32_t tag_{k};" for k in keys)
    lanes += "uint16_t f_x;" if kind == "world" else "uint16_t f_value;"
    lanes += "".join(f"uint{8 if small else 16}_t key_{k};" for k in keys)
    if kind == "world":
        lanes += "uint8_t f_energy;"
    row = re.search(r"struct \{ uint32_t f_id; [^{}]+ \} value;", code)[0]
    code = change(code, row, "struct { uint32_t f_id; " + lanes + " } value;")

    def write(dest, key, src):
        tag = f"({src}).generation"
        if small:
            tag += f" | ((({src}).slot >> 8) << 24)"
        return f"{dest}.tag_{key}={tag}; {dest}.key_{key}=({src}).slot;"

    before, fast = code.split("size_t fn_run(")
    for k in keys:
        tag = f"slot->value.tag_{k}"
        slot = f"slot->value.key_{k}"
        if small:
            slot += f" | (({tag} >> 24) << 8)"
            tag += " & 16777215u"
        before = change(before, f"slot->value.f_{k} = value.f_{k};",
                        write("slot->value", k, f"value.f_{k}"))
        before = change(before, f".f_{k}=slot->value.f_{k}",
                        f".f_{k}=(NLocalLink){{{slot},{tag}}}")
        pattern = rf"(v_\w+\.data\[\(t\d+\).slot\].value)\.f_{k}=(t\d+|\(NLocalLink\)\{{0\}});"
        fast, n = re.subn(pattern, lambda m: write(m[1], k, m[2]), fast)
        if not n:
            raise ValueError(k)
    return before + "size_t fn_run(" + fast


if __name__ == "__main__":
    compare.ENTITIES = {k: compare.ENTITIES[k] for k in DIGEST}
    compare.MODES = MODES
    compare.source = build
    with tempfile.TemporaryDirectory() as tmp:
        compare.run(Path(tmp))
