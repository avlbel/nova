"""Automatic local Store specialization and the original checked path."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from nova01 import Compiler

HERE = Path(__file__).parent
TYPE = """entity Task {
    parent: Task?
    id: usize
    key: usize
}
"""
LOOP = TYPE + """fn first(limit: usize) -> usize {
    var tasks = Store<Task>(2)
    var cursor: usize = 0
    while cursor < limit {
        let v = cursor + 1
        let h = tasks.create(Task { parent: none, id: v, key: 1 })
        return tasks.read(h).key
    }
    return 0
}
"""


class CompactTests(unittest.TestCase):
    def execute(self, code, probe, extra=(), error=None):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["cc", "-std=c11", "-O3", "-pedantic-errors", *extra,
                            "-x", "c", "-", "-o", "app"], input=code + probe,
                           text=True, cwd=d, check=True)
            p = subprocess.run(["./app"], cwd=d, capture_output=True, text=True, timeout=5)
            if error:
                self.assertNotEqual(p.returncode, 0)
                self.assertIn("Nova trap: " + error, p.stderr)
            else:
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_automatic_queues(self):
        for i in (1, 2):
            src = (HERE / f"queue/entity/access/bind{i}.nova").read_text()
            c = Compiler(src, opt_ranges=True)
            code = c.build(True)
            self.assertEqual(c.info["run"]["compact_store"]["guards"], ["v_n <= UINT32_MAX"])
            self.assertNotIn("NLocalLink", Compiler(src, compact=False).build(True))
            self.execute(code, """
_Static_assert(sizeof(Slot_Local_Store_0_Job)==32, "cell");
_Static_assert(sizeof(NLocalLink)==8, "link");
int main(void){
    if(fn_run(5000000,1741,7)!=339602863) return 1;
    if(!lanes_Local_Store_0_Job[0].data || lanes_Store_0_Job[0].data) return 2;
    for(size_t w=1;w<=8;w++)
        if(fn_run(500,123,w)!=slow_run(500,123,w)) return 3;
    return 0;
}
""", ["-DNOVA_CAP=8"])

    def test_dispatch_without_billions_of_iterations(self):
        code = Compiler(LOOP).build(True)
        self.execute(code, """
int main(void){
    if(fn_first(UINT32_MAX)!=1 || lanes_Store_0_Task[0].data) return 1;
    if(fn_first((size_t)UINT32_MAX+1)!=1 || !lanes_Store_0_Task[0].data) return 2;
    return 0;
}
""", ["-DNOVA_STATIC_STACKS", "-DNOVA_CAP=2"])

    def test_repeated_id_and_snapshot(self):
        src = TYPE + """fn check() -> usize {
    var tasks = Store<Task>(2)
    let old = tasks.create(Task { key: 1, id: 7, parent: none })
    tasks.delete(old)
    let h = tasks.create(Task { key: 1, id: 7, parent: old })
    if tasks.has(old) || tasks.delete(old) { return 1 }
    if let copy = tasks[h] {
        tasks.set_parent(h, h)
        if tasks.has(copy.parent) || !tasks.has(tasks.read(h).parent) { return 2 }
        if copy.id == 7 && copy.key == 1 { return 0 }
    }
    return 3
}
"""
        code = Compiler(src).build(True)
        self.assertIn("Local_Store_0_Task", code)
        self.execute(code, "int main(void){return fn_check();}")
        self.execute(code, """
int main(void){
    Local_Store_0_Task s=open_Local_Store_0_Task(NULL,1,"test");
    s.data[0].value.generation=UINT32_MAX;
    create_Local_Store_0_Task(&s,(Local_S_Task){.f_id=1},"test");
    return 0;
}
""", error="store generation exhausted")

    def test_original_capacity(self):
        code = Compiler(LOOP).build(True)
        self.execute(code, "int main(void){fn_first(1);return 0;}",
                     ["-DNOVA_STACK_BYTES=40"], "stack capacity")

    def test_unproved_cases(self):
        for src in [
            LOOP.replace("id: v", "id: 0"),
            LOOP.replace("id: v", "id: 4294967296"),
            LOOP.replace("id: v", "id: limit"),
            LOOP.replace("let v =", "cursor = limit\n        let v ="),
            LOOP.replace("let v =", "var v =").replace(
                "let h =", "if limit == 5 { v = 0 }\n        let h ="),
            LOOP.replace("return tasks.read", "tasks.set_id(h, 0)\n        return tasks.read"),
            LOOP.replace("var cursor", "var other = Store<Task>(1)\n    var cursor"),
            LOOP.replace("limit: usize", "limit: usize, foreign: Task?"),
            LOOP.replace("cursor + 1", "helper(cursor)") +
            "fn helper(x: usize) -> usize { return x }",
        ]:
            with self.subTest(src=src):
                code = Compiler(src).build(True)
                self.assertNotIn("NLocalLink", code)
                self.assertNotIn("NIndex", code)

    def test_zero_and_wide_ids_keep_full_value(self):
        src = LOOP.replace("id: v", "id: limit").replace("read(h).key", "read(h).id")
        self.execute(Compiler(src).build(True), """
int main(void){return fn_first((size_t)UINT32_MAX+1)!=(size_t)UINT32_MAX+1;}
""")
        self.execute(Compiler(LOOP.replace("id: v", "id: 0")).build(True),
                     "int main(void){return fn_first(2)!=1;}")

    def test_mixed_payload_and_reused_id(self):
        src = """entity Sample {
    active: bool
    key: usize
    offset: i32
    parent: Sample?
    count: usize
    id: usize
    generation: bool
}
fn probe() -> i32 {
    var s = Store<Sample>(2)
    let h = s.create(Sample {
        key: 1, id: 5, active: true, offset: -2147483648,
        parent: none, count: 4294967297, generation: false
    })
    let before = s.read(h)
    s.set_count(h, 8589934593)
    s.set_active(h, false)
    s.set_generation(h, true)
    s.set_offset(h, 2147483647)
    s.set_parent(h, h)
    if before.offset != -2147483648 || !before.active || before.generation { return 1 }
    if before.count != 4294967297 || s.has(before.parent) { return 2 }
    if let after = s[s.find(1)] {
        if after.active || !after.generation || after.offset != 2147483647 { return 3 }
        if after.count != 8589934593 || !s.has(after.parent) { return 4 }
    } else { return 5 }
    s.delete(h)
    let next = s.create(Sample { key: 1, id: 5, active: false, offset: 0, parent: h, count: 0, generation: false })
    if s.has(h) || s.delete(h) || !s.has(next) { return 6 }
    if s.read(next).count != 0 || s.read(next).generation { return 7 }
    return 0
}
"""
        c = Compiler(src)
        code = c.build(True)
        self.assertEqual(c.info["probe"]["compact_store"]["payload_order"],
                         ["count", "offset", "parent", "active", "generation"])
        main = "int main(void){return fn_probe();}"
        self.execute(code, """
_Static_assert(sizeof(Slot_Local_Store_0_Sample)==32, "mixed layout");
""" + main, ["-DNOVA_STATIC_STACKS", "-DNOVA_CAP=2"])
        self.execute(Compiler(src, compact=False).build(True), main)

    def test_nested_record_falls_back(self):
        src = "struct Data { value: usize }\n" + LOOP.replace(
            "parent: Task?", "parent: Task?\n    extra: Data"
        ).replace("parent: none", "parent: none, extra: Data { value: 7 }")
        code = Compiler(src).build(True)
        self.assertNotIn("NLocalLink", code)
        self.execute(code, "int main(void){return fn_first(1)!=1;}")

    def test_generalization_programs(self):
        for kind, entity, size in [
            ("tree", "Branch", 4), ("world", "Actor", 32), ("cache", "Entry", 24)
        ]:
            with self.subTest(kind=kind):
                src = (HERE / f"generalization/{kind}.nova").read_text()
                code = Compiler(src, opt_ranges=True).build(True)
                layout = {"tree":"Dense", "world":"Birth", "cache":"Birth48"}[kind]
                self.execute(code, f"""
_Static_assert(sizeof(Slot_{layout}_Store_0_{entity})=={size}, "layout");
int main(void){{
    for(size_t w=1;w<=16;w++)
        if(fn_run(1000,123,w)!=slow_run(1000,123,w)) return 1;
    return 0;
}}
""", ["-DNOVA_CAP=32"])

    def test_birth_requires_unique_monotone_ids(self):
        src = (HERE / "generalization/world.nova").read_text()
        birth = next(row for row in src.splitlines() if "world.create" in row)
        for old, new in [
            ("id: i + 1", "id: 1"),
            ("i = i + 1", "i = 0"),
            ("let a = r", "i = 0\n        let a = r"),
            ("let a = r", "if r == 1 { continue }\n        let a = r"),
            ("world.set_x(h, pos)", "world.set_id(h, pos)"),
            (birth, birth + "\n" + birth),
            (birth, "            loop {\n" + birth + "\n                break\n            }"),
        ]:
            with self.subTest(new=new):
                c = Compiler(src.replace(old,new))
                c.build(True)
                self.assertNotIn("Birth", c.info["run"].get("compact_store", {}).get("layout",""))

    def test_birth48_dispatch_and_identity(self):
        src = (HERE / "generalization/cache.nova").read_text().replace(
            "value: usize", "value: int[0..65520]")
        comp = Compiler(src)
        code = comp.build(True)
        plan = comp.info["run"]["compact_store"]
        self.assertEqual(plan["generation"], "id")
        self.assertIn("v_width <= 32768", plan["guards"])
        self.execute(code, """
_Static_assert(sizeof(Slot_Birth48_Store_0_Entry)==20,"packed");
int main(void) {
    if(fn_run(100000,7,32768)==0 || lanes_Store_0_Entry[0].data) return 1;
    if(fn_run(100000,7,32769)!=slow_run(100000,7,32769)) return 2;
    Birth48_Store_0_Entry s=open_Birth48_Store_0_Entry(NULL,65536,"test");
    Birth48_S_Entry e={.f_id=UINT32_MAX-2,.f_key=65535};
    NLocalLink old=create_Birth48_Store_0_Entry(&s,e,"test");
    e.f_prev=old; e.f_key=0; e.f_id++;
    NLocalLink keep=create_Birth48_Store_0_Entry(&s,e,"test");
    NLocalLink saved=snapshot_Birth48_Store_0_Entry(&s,keep).f_prev;
    if(saved.slot!=65535 || saved.generation!=UINT32_MAX-2) return 3;
    if(!delete_Birth48_Store_0_Entry(&s,saved)) return 4;
    e.f_id++; e.f_key=65535;
    NLocalLink newer=create_Birth48_Store_0_Entry(&s,e,"test");
    if(delete_Birth48_Store_0_Entry(&s,saved)) return 5;
    if(!has_Birth48_Store_0_Entry(&s,newer)) return 6;
    leave_frame(&s.frame);
    return 0;
}
""")

    def test_birth_capacity_variants(self):
        src = (HERE / "generalization/cache.nova").read_text()
        for capacity, layout in [("65536","Birth48"), ("65537","Birth"),
                                 ("width + 1","Birth"), ("width","Birth48"),
                                 ("2 * width","Birth48")]:
            comp = Compiler(src.replace("Store<Entry>(width * 2)", "Store<Entry>(" + capacity + ")"))
            comp.build(True)
            self.assertEqual(comp.info["run"]["compact_store"]["layout"],layout)

    def test_birth_and_local_coexist(self):
        src = (HERE / "generalization/cache.nova").read_text()
        plain = src[src.index("fn run"):].replace("fn run","fn plain").replace("id: i + 1","id: 1")
        wide = src[src.index("fn run"):].replace("fn run","fn wide").replace(
            "Store<Entry>(width * 2)", "Store<Entry>(width + width)")
        comp = Compiler(src + "\n" + plain + "\n" + wide)
        code = comp.build(True)
        self.assertEqual([comp.info[x]["compact_store"]["layout"] for x in ("run","plain","wide")],
                         ["Birth48","Local","Birth"])
        self.execute(code, """
int main(void){
    return fn_run(3000,7,32)!=fn_wide(3000,7,32) ||
           fn_plain(3000,7,32)==0;
}
""")

    def test_sparse_index_and_absent_keys(self):
        src = TYPE + """fn sparse() -> usize {
    var tasks = Store<Task>(4)
    var refs = Array<Task?>()
    refs.push(none)
    refs.push(tasks.find(0))
    let first = tasks.create(Task { key: 0, id: 8, parent: none })
    refs.push(first)
    let last = tasks.create(Task { key: 3, id: 8, parent: refs[2] })
    if tasks.has(refs[0]) || tasks.has(refs[1]) || tasks.has(tasks.find(1)) { return 1 }
    if tasks.has(tasks.read(first).parent) { return 2 }
    if let child = tasks[last] && let parent = tasks[child.parent] {
        if parent.key == 0 && parent.id == 8 && child.key == 3 { return 0 }
    }
    return 3
}
"""
        c = Compiler(src)
        code = c.build(True)
        self.assertEqual(c.info["sparse"]["compact_store"]["layout"], "Index")
        self.execute(code, """
_Static_assert(sizeof(Slot_Index_Store_0_Task) == 8, "sparse");
_Static_assert(sizeof(NIndex) == 4, "index");
int main(void){return fn_sparse() || fn_sparse();}
""", ["-DNOVA_STATIC_STACKS", "-DNOVA_CAP=4"])
        duplicate = src.replace("key: 3", "key: 0")
        self.execute(Compiler(duplicate).build(True), "int main(void){return fn_sparse();}",
                     error="occupied store key")

    def test_dense_initialization_and_holes(self):
        src = TYPE + """fn fill(n: usize) -> usize {
    var tasks = Store<Task>(n)
    var i: usize = 0
    while i < n {
        if tasks.has(tasks.find(i)) { return 10 }
        tasks.create(Task { key: i, id: i + 1, parent: none })
        i = i + 1
    }
    if tasks.has(none) { return 11 }
    return tasks.read(tasks.find(0)).id
}
"""
        c = Compiler(src)
        code = c.build(True)
        self.assertTrue(c.info["fill"]["compact_store"]["derived_id"])
        self.execute(code, """
int main(void){return fn_fill(8)!=1 || fn_fill(3)!=1;}
""", ["-DNOVA_CAP=8"])
        self.execute(code, "int main(void){return fn_fill(0);}", error="store key out of range")
        for changed in [
            src.replace("id: i + 1", "id: 5"),
            src.replace("key: i", "key: n - 1 - i"),
            src.replace("i = i + 1", "i = i + 2"),
            src.replace("tasks.create", "if i == 2 { i = i + 1\ncontinue }\ntasks.create"),
            src.replace("tasks.create", "if i != 3 { tasks.create").replace("none })", "none }) }"),
        ]:
            with self.subTest(changed=changed):
                variant = Compiler(changed)
                variant.build(True)
                self.assertNotEqual(variant.info["fill"].get("compact_store", {}).get("layout"), "Dense")

    def test_conditional_delete_keeps_generations_in_same_module(self):
        src = LOOP + """fn reuse(flag: bool) -> usize {
    var tasks = Store<Task>(1)
    let h = tasks.create(Task { key: 0, id: 7, parent: none })
    if flag {
        tasks.delete(h)
        tasks.create(Task { key: 0, id: 7, parent: none })
        if tasks.has(h) { return 1 }
    }
    return 0
}
"""
        c = Compiler(src)
        code = c.build(True)
        self.assertEqual(c.info["first"]["compact_store"]["layout"], "Index")
        self.assertEqual(c.info["reuse"]["compact_store"]["layout"], "Local")
        self.execute(code, """
int main(void){return fn_first(2)!=1 || fn_reuse(true) || fn_reuse(false);}
""")
