"""Same hand-written C, oracle, drivers and paired schedule as compare.py."""
from pathlib import Path
import sys
import tempfile
import compare

sys.path.insert(0, str(compare.ROOT))
from nova01 import Compiler

source = compare.source


def build(kind, mode, *, birth=True):
    if mode != "nova":
        return source(kind, "nova" if mode == "usize" else mode)
    text = (compare.ROOT / "generalization" / (kind + ".nova")).read_text()
    fields = {"world": {"energy": "1..7", "x": "0..4095"},
              "cache": {"value": "0..65520"}}[kind]
    for field, interval in fields.items():
        old = f"    {field}: usize\n"
        assert text.count(old) == 1
        text = text.replace(old, f"    {field}: int[{interval}]\n")
    comp = Compiler(text, opt_ranges=True, birth=birth)
    code = comp.build(library=True)
    assert '"range int[' not in code
    return compare.instrument(code, kind, comp.info["run"]["compact_store"]["layout"])


if __name__ == "__main__":
    compare.ENTITIES = {k: compare.ENTITIES[k] for k in ("world", "cache")}
    compare.MODES = ("c", "usize", "nova")
    compare.source = build
    with tempfile.TemporaryDirectory() as tmp:
        compare.run(Path(tmp))
