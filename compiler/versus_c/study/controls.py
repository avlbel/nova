"""Diagnostic variants only. Never use these reduced checks on other inputs."""

import re


def variants(src):
    # This LRU repairs every link to an evicted node before reusing its slot.
    # Only for validated workloads, no change to the checked Nova compiler.
    a, b = src.split("size_t fn_run(")
    a += "size_t fn_run("
    arith, n = re.subn(r'^check\(.*,"overflow",.*$', "", b, flags=re.M)
    refs, m = re.subn(
        r'^check\(has_Birth48_.*,"invalid entity handle",.*$', "", b, flags=re.M
    )
    assert (n, m) == (12, 7), (n, m)
    both = re.sub(r'^check\(.*,"overflow",.*$', "", refs, flags=re.M)
    signature = """h.slot < s->len && s->data[h.slot].value.f_id != 0 &&
           s->data[h.slot].value.f_id == h.generation"""
    assert a.count(signature) == 1
    simple = a.replace(signature, "h.generation != 0")
    return dict(
        noarith=a + arith, norecheck=a + refs, both=a + both, presence=simple + both
    )


def indices(src):
    # For LRU only, encode null as UINT32_MAX and use the generation word
    # as a presence flag after loading a stored link. No stale links allowed.
    src = src.replace(
        "uint32_t tag_prev;uint32_t tag_next;uint16_t key_prev;uint16_t key_next;",
        "uint32_t key_prev;uint32_t key_next;",
    )
    for k in ("prev", "next"):
        src = src.replace(
            f"slot->value.key_{k},slot->value.tag_{k}",
            f"slot->value.key_{k},slot->value.key_{k}!=UINT32_MAX",
        )
    pattern = r"(slot->value|v_cache\.data\[\(t\d+\).slot\].value)\.tag_(prev|next)=([^;]+)\.generation;\1\.key_\2=\(uint16_t\)\3\.slot;"
    src, n = re.subn(
        pattern,
        lambda m: f"{m[1]}.key_{m[2]}={m[3]}.generation ? {m[3]}.slot : UINT32_MAX;",
        src,
    )
    assert n == 8 and ".tag_" not in src
    return src
