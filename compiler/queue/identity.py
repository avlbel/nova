"""Offline storage specialization for the two audited queues only."""
import re
import sys
import tempfile
from pathlib import Path

from layouts import layout, run

# Slot size, excluding the separate bookmark array. Verified by C.
SIZES = dict(base=64, keyless=56, identity=64, sentinel=56, both=48,
             local8=48, compact=32)


def specialize(name, original, mode):
    # layout checks the full generated program digest against AUDIT.
    c = layout(name, original, "local8" if mode in ("local8", "compact", "separate") else "base")
    if mode in ("keyless", "both", "compact", "separate"):
        # Keep the source-level snapshot intact, including the logical key.
        c = c.replace("    S_Job value;", """    struct {
        size_t f_id;
        NLink f_dep, f_prev, f_next;
    } value;""")
        fields = ["f_id", "f_dep", "f_prev", "f_next"]
        c = c.replace("slot->value = value;", "\n    ".join(
            f"slot->value.{f} = value.{f};" for f in fields))
        def load(m):
            k = m[1] + ".slot"
            return "(S_Job){" + k + "," + ",".join(
                f"v_jobs.data[{k}].value.{f}" for f in fields) + "};"
        c, count = re.subn(r"v_jobs\.data\[\((t\d+)\)\.slot\]\.value;", load, c)
        if count != 2:
            raise ValueError("unexpected snapshot loads")
    if mode in ("identity", "sentinel", "both", "compact"):
        # At most one creation per i, id = i+1. No id mutation or escaping links.
        c = c.replace("    uint32_t generation;\n", "")
        c = c.replace('    check(slot->generation < UINT32_MAX, "store generation exhausted", site);\n', "")
        c = c.replace("++slot->generation", "slot->generation")
        c = c.replace("slot->generation", "(uint32_t)slot->value.f_id")
        c = c.replace("s->data[h.slot].generation", "s->data[h.slot].value.f_id")
    if mode == "separate":
        c = c.replace("        size_t f_id;", "        uint32_t f_id;")
    if mode in ("identity", "sentinel", "both", "compact", "separate"):
        c = c.replace("size_t t1 = v_width;", """check(v_n <= UINT32_MAX, "outside specialization", "run");
size_t t1 = v_width;""")
        if "outside specialization" not in c:
            raise ValueError("guard missing")
    if mode in ("sentinel", "both", "compact", "separate"):
        c = c.replace("    bool live;\n", "")
        live = "s->data[h.slot].value.f_id != 0" if mode == "separate" else "h.generation != 0"
        c = c.replace("s->data[h.slot].live &&", live + " &&")
        c = c.replace("s->data[h.slot].live = false;", "s->data[h.slot].value.f_id = 0;")
        c = c.replace("    slot->live = true;\n", "").replace("!slot->live", "!slot->value.f_id")
    size = 32 if mode == "separate" else SIZES[mode]
    return c + f'\n_Static_assert(sizeof(Slot_Store_0_Job)=={size}, "cell size");\n'


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        modes = ("base", "compact", "separate", "array") if sys.argv[1:] == ["--control"] else (*SIZES, "array")
        run(Path(tmp), modes, specialize)
