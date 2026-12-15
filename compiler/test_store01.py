"""Conformance of keyed stores, handles and guarded value snapshots."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from nova01 import Compiler, Error

HERE = Path(__file__).parent
JOB = """entity Job {
    key: usize
    cost: usize
    parent: Job?
}
"""
SETUP = """var jobs = Store<Job>(2)
let h = jobs.create(Job { key: 0, cost: 41, parent: none })
"""


def main(body):
    return JOB + "fn main() -> i32 {\n" + body + "\nreturn 0\n}"


class StoreTests(unittest.TestCase):
    def execute(self, source, trap=None, static=False, probe=""):
        code = Compiler(source, opt_ranges=True).build(bool(probe))
        with tempfile.TemporaryDirectory() as d:
            flags = ["-DNOVA_STATIC_STACKS"] if static else []
            subprocess.run(
                [
                    "cc",
                    "-std=c11",
                    "-O3",
                    "-pedantic-errors",
                    "-DNOVA_CAP=8",
                    *flags,
                    "-x",
                    "c",
                    "-",
                    "-o",
                    "app",
                ],
                cwd=d,
                input=code + probe,
                text=True,
                check=True,
            )
            p = subprocess.run(
                ["./app"], cwd=d, capture_output=True, text=True, timeout=10
            )
            if trap:
                self.assertNotEqual(p.returncode, 0)
                self.assertIn("Nova trap: " + trap, p.stderr)
            else:
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_example(self):
        self.execute((HERE / "examples/v01/entity.nova").read_text(), static=True)

    def test_queues_without_preprocessor(self):
        for trial in (1, 2):
            for path in (f"access/bind{trial}.nova", f"trial{trial}/queue.nova"):
                with self.subTest(path=path):
                    self.execute(
                        (HERE / "queue/entity" / path).read_text(),
                        probe="""
int main(void) {
    return fn_run(0, 2, 1) != 0 || fn_run(5000000, 1741, 7) != 339602863;
}
""",
                    )

    def test_foreign_stale_and_snapshots(self):
        self.execute(main(SETUP + """
var other = Store<Job>(2)
let first = other.create(jobs.read(h))
if other.has(h) || jobs.delete(first) { return 1 }
if let x = other[h] { return 2 }
if let x = jobs[h] && x.cost == 41 {
    jobs.set_cost(h, 55)
    if x.cost != 41 || jobs.read(h).cost != 55 { return 3 }
} else { return 4 }
jobs.delete(h)
let fresh = jobs.create(Job { key: 0, cost: 44, parent: h })
if jobs.has(h) || jobs.delete(h) || !jobs.has(fresh) { return 5 }
if let x = jobs[h] { return 6 }
if let x = jobs[jobs.find(1)] { return 7 }
if false && let x = jobs[jobs.find(2)] { return 8 }
if let x = jobs[none] && jobs.has(jobs.find(2)) { return 9 }
"""))

    def test_methods_across_functions(self):
        self.execute(JOB + """
fn build() -> Store<Job> {
    var s = Store<Job>(3)
    s.create(Job { key: 2, cost: 1, parent: none })
    return s
}
fn add(s: &mut Store<Job>, h: Job?) {
    if let j = s[h] {
        s.set_cost(h, j.cost + 1)
    }
}
fn inspect(s: &Store<Job>, h: Job?) -> usize {
    if let j = s[h] { return j.cost }
    return 0
}
fn main() -> i32 {
    let a = build()
    let h = a.find(2)
    var b = a
    add(&mut b, h)
    if inspect(&b, h) != 2 || inspect(&b, none) != 0 { return 1 }
    return 0
}""")

    def test_store_scope_reuse(self):
        self.execute(main("""var saved: Job? = none
var i: usize = 0
while i < 50 {
    var s = Store<Job>(8)
    if s.has(s.find(0)) { return 1 }
    let h = s.create(Job { key: 0, cost: i, parent: saved })
    if s.has(saved) { return 2 }
    saved = h
    i = i + 1
    if i < 25 { continue }
}"""))

    def test_generation_exhaustion(self):
        self.execute(
            JOB + """fn make() -> Store<Job> { return Store<Job>(1) }""",
            trap="store generation exhausted",
            probe="""
int main(void){
    Store_0_Job s=fn_make();
    s.data[0].generation=UINT32_MAX;
    create_Store_0_Job(&s,(S_Job){0},"probe");
    return 0;
}
""",
        )

    def test_guard_does_not_authorize_later_invalid_access(self):
        for body in [
            """if jobs.has(h) {
    jobs.delete(h)
    jobs.create(Job { key: 0, cost: 0, parent: none })
    jobs.set_cost(h, 55)
}""",
            """var selected = h
if let job = jobs[selected] {
    selected = none
    jobs.read(selected)
}""",
            """var other = Store<Job>(2)
other.create(jobs.read(h))
if jobs.has(h) { other.set_cost(h, 55) }""",
            """if let job = jobs[h] {
    remove(&mut jobs, h)
    jobs.read(h)
}""",
        ]:
            with self.subTest(body=body):
                self.execute(
                    main(SETUP + body) + """
fn remove(s: &mut Store<Job>, x: Job?) { s.delete(x) }
""",
                    trap="invalid entity handle",
                )

    def test_traps(self):
        for line, reason in [
            ("jobs.read(h)\njobs.delete(h)\njobs.read(h)", "invalid entity handle"),
            ("jobs.set_parent(none, h)", "invalid entity handle"),
            ("jobs.create(jobs.read(h))", "occupied store key"),
            ("jobs.find(2)", "store key out of range"),
            (
                "jobs.create(Job { key: 2, cost: 1, parent: h })",
                "store key out of range",
            ),
            ("let large = Store<Job>(9)", "stack capacity"),
        ]:
            with self.subTest(line=line):
                self.execute(main(SETUP + line), trap=reason)

    def test_type_errors(self):
        for line in [
            "let a = Store<usize>(2)",
            "let a = Store<Job?>(2)",
            "let a: usize? = none",
            "let a = none",
            "jobs.has(0)",
            "jobs.has(Link<Job>())",
            "jobs.set_key(h, 1)",
            "jobs.set_cost(h, true)",
            "let a = jobs\na.delete(h)",
            "let a = jobs\njobs.has(h)",
            "if let a = jobs[h] {}\nlet b = a.cost",
            "if let a = jobs[h] {} else { let b = a.cost }",
            "if let a = jobs[h] || true {}",
            "if let a = jobs[h] { a.cost = 1 }",
            "if let h = jobs[h] {}",
            "let a = jobs[h]",
            "let a = &jobs.read(h).cost",
            "let a: Other? = h",
            "var a = Store<Other>(2)\na.has(h)",
        ]:
            with self.subTest(line=line), self.assertRaises(Error):
                Compiler("entity Other { key: usize }\n" + main(SETUP + line)).build()
        with self.assertRaisesRegex(Error, "key: usize"):
            Compiler("entity Missing { id: usize }").build(True)

    def test_multiple_kinds_and_chained_bindings(self):
        self.execute(JOB + """entity Team {
    key: usize
    leader: Job?
}
fn main() -> i32 {
    var people = Store<Job>(1)
    var teams = Store<Team>(1)
    let h = people.create(Job { key: 0, cost: 9, parent: none })
    var pending = Array<Job?>()
    pending.push(h)
    let g = teams.create(Team { key: 0, leader: pending[0] })
    if let team = teams[g] && let leader = people[team.leader] {
        people.delete(h)
        if leader.cost != 9 || people.has(team.leader) { return 1 }
        teams.set_leader(g, none)
        if let missing = people[teams.read(g).leader] { return 2 }
        return 0
    }
    return 3
}""")

    def test_condition_evaluates_handle_once(self):
        self.execute(JOB + """fn take(s: &mut Array<Job?>) -> Job? {
    let v = s[0]
    s.remove(0)
    return v
}
fn main() -> i32 {
    var jobs = Store<Job>(1)
    var pending = Array<Job?>()
    pending.push(jobs.create(Job { key: 0, cost: 10, parent: none }))
    if let job = jobs[take(&mut pending)] {
        if pending.len == 0 { return 0 }
    }
    return 1
}""")
