"""Direct tests for stale handles, independent of the queue digest."""
from pathlib import Path
import subprocess as sp
import sys
import tempfile

from proto import lower

SOURCE = """entity Item {
    key: usize
    value: usize
    parent: Item?
}
fn run(n: usize, seed: usize, width: usize) -> usize {
    var items = Store<Item>(width)
    let old = items.create(Item { key: 0, value: 10, parent: none })
    let child = items.create(Item { key: 1, value: 20, parent: old })
    if !items.delete(old) { return 1 }
    let fresh = items.create(Item { key: 0, value: 30, parent: none })
    let view = items.read(child)
    if items.has(view.parent) || items.has(old) { return 2 }
    if items.delete(old) || !items.has(fresh) { return 3 }
    if n == 1 {
        let v = items.read(old)
        return v.value
    }
    if n == 2 { items.set_value(old, 99) }
    if n == 3 { items.create(Item { key: 0, value: 40, parent: none }) }
    items.set_parent(child, fresh)
    let updated = items.read(child)
    let v = items.read(updated.parent)
    return v.value
}
"""

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp)
    for layout in ("dense", "pool", "packed"):
        src = path/"items.nova"
        src.write_text(lower(SOURCE, layout))
        c = sp.check_output([sys.executable, "../../nova01.py", "--library",
                             "--emit-c", "--opt-ranges", src], text=True)
        driver = """
int main(int argc, char **argv) {
    return fn_run(atoi(argv[1]), 0, 2) == 30 ? 0 : 1;
}
"""
        sp.run(["cc", "-std=c11", "-O3", "-DNOVA_CAP=2", "-x", "c",
                "-", "-o", "test"], cwd=path, input=c+driver, text=True, check=True)
        for i in range(4):
            p = sp.run(["./test", str(i)], cwd=path, capture_output=True)
            if i == 0:
                p.check_returncode()
            elif p.returncode == 0 or b"Nova trap:" not in p.stderr:
                raise RuntimeError((layout, i, p))
        print(layout, "PASS")
