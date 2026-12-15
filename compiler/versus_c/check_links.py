"""Boundary, deletion, fallback and negative control tests for link_study."""
import os
import subprocess as sp
import tempfile
from pathlib import Path

from link_study import build, change, FIELDS
from compare import CC, ENTITIES, other_model, ROOT
from birth_proof import prove
from nova01 import Compiler


def execute(tmp, source):
    exe = tmp / "probe"
    sp.run(CC + ["-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                 "-no-pie", "-x", "c", "-", "-o", exe], input=source, text=True, check=True)
    sp.run([exe], env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"), check=True)


def probe(kind, mode):
    elem = "Local_S_" + ENTITIES[kind]
    name = "Local_Store_0_" + ENTITIES[kind]
    key = FIELDS[kind][0]
    width = 65536 if kind == "world" else 32768
    top = 16777215 if mode == "bits40" else 4294967295
    return f"""
#include <assert.h>
int main(void) {{
    {name} s = open_{name}(NULL,65536,"test");
    {elem} row = {{.f_key=65535,.f_id={top-2}u}};
    NLocalLink old = create_{name}(&s,row,"test");
    row.f_key=0;
    row.f_id++;
    row.f_{key}=old;
    NLocalLink other = create_{name}(&s,row,"test");
    NLocalLink stored = snapshot_{name}(&s,other).f_{key};
    assert(stored.slot==65535 && stored.generation=={top-2}u);
    assert(has_{name}(&s,stored));
    assert(delete_{name}(&s,old));
    assert(!has_{name}(&s,stored));
    row.f_key=65535;
    row.f_id++;
    NLocalLink fresh = create_{name}(&s,row,"test");
    assert(has_{name}(&s,fresh));
    assert(!has_{name}(&s,stored));
    assert(!delete_{name}(&s,stored));
    assert(has_{name}(&s,fresh));
    leave_frame(&s.frame);
    assert(fn_run(5000000,1741,7)==slow_run(5000000,1741,7));
    assert(fn_run(100000,7,{width})==slow_run(100000,7,{width}));
    assert(fn_run(100000,7,{width+1})==slow_run(100000,7,{width+1}));
    return 0;
}}
"""


def main(tmp):
    original = (ROOT / "generalization/world.nova").read_text()
    assert prove(original) == "n"
    birth = next(line for line in original.splitlines() if "world.create" in line)
    for old, new in [
        ("id: i + 1", "id: 1"),
        ("i = i + 1", "i = 0"),
        ("let a = r", "i = 0\n        let a = r"),
        ("let a = r", "if r == 1 { continue }\n        let a = r"),
        ("world.set_x(h, pos)", "world.set_id(h, pos)"),
        (birth, birth + "\n" + birth),
        (birth, "            loop {\n" + birth + "\n                break\n            }"),
    ]:
        altered = change(original, old, new)
        Compiler(altered).build(True)
        assert prove(altered) is None, new
    for kind in FIELDS:
        for mode in ("birth", "bits48", "bits40"):
            code = build(kind, mode)
            execute(tmp, code + probe(kind, mode))
            if mode != "birth":
                # Instrument the actual slow branch to count dispatches.
                code = change(code, "static size_t slow_run(",
                              "static int calls; static size_t slow_run(")
                code = change(code, "static size_t slow_run(size_t v_n, size_t v_seed, size_t v_width) {",
                              "static size_t slow_run(size_t v_n, size_t v_seed, size_t v_width) { ++calls;")
                width = 65536 if kind == "world" else 32768
                extra = "fn_run(16777216,7,3); assert(calls==2);" if mode=="bits40" else ""
                execute(tmp, code + f"""
#include <assert.h>
int main(void) {{
    fn_run(10,7,{width}); assert(calls==0);
    fn_run(10,7,{width+1}); assert(calls==1);
    {extra}
}}
""")
            print(kind, mode, "passed", flush=True)

    # Break only identity comparisons for non-null handles in this negative control.
    code = change(build("world","birth"),
                  "s->data[h.slot].value.f_id == h.generation", "h.generation != 0")
    expected = other_model("world", 10000, 7, 3)
    execute(tmp, code + f"""
#include <assert.h>
int main(void) {{
    size_t bad = fn_run(10000,7,3);
    printf("world: expected {expected}, index alone %zu\\n",bad);
    assert(bad != {expected});
}}
""")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(tmp))
