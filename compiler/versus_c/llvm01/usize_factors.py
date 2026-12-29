"""Two fixed 2x2 controls on one archived module. Never rewrites user programs."""
from argparse import ArgumentParser
from dataclasses import dataclass
import json
import os
from pathlib import Path
import resource
from statistics import median
import subprocess as sp
from tempfile import TemporaryDirectory

import usize_time as t
import usize_compact as u
import usize_report as stats
import runtime
from versus_c.llvm01 import cursor
from versus_c.residue.series import Case

ROOT = u.HERE / "usize-factors"
SOURCE = (t.ROOTS[0] / "usize_b4.c").read_text()
STAMP = "d8edef183ffdf7915d75264d0113431d525f08665dba45f13af3067876c34773"
CB = ("owner", "fields", "bound", "both")
IR = ("llvm", "ir_fields", "ir_bound", "ir_both")
MODES = ("c", *CB, *IR)


def contrasts(group):
    base, fields, bound, both = group
    return ((base, fields), (base, bound), (base, both),
            (fields, both), (bound, both))


PAIRS = (*(('c', m) for m in MODES), *contrasts(CB), *contrasts(IR), ("both", "ir_both"))
assert len(set(PAIRS)) == len(PAIRS) == 20


def presuppositions():
    assert runtime.digest(SOURCE.encode()) == STAMP
    assert (t.ROOTS[1] / "usize_b4.c").read_text() == SOURCE
    graph, = cursor.checked_graphs(u.NOVA, library=True).values()
    plan = cursor.plan(graph)
    assert graph.ops[plan.loop].site == "5:5"
    assert graph.ops[plan.param].type == "&mut Array<usize>"
    assert [graph.ops[i].site for i in plan.indices] == ["8:13"]
    assert [graph.ops[i].site for i in plan.increments] == ["9:21"]
    assert cursor.lower(u.NOVA, "llvm") == u.Kernel(u.NOVA, "llvm").generate()


def manual(mode):
    # These are controls on the frozen bytes above, not a C parser or an optimizer.
    assert mode in CB and runtime.digest(SOURCE.encode()) == STAMP
    start, loop, tail = SOURCE.partition("for(;;){")
    body, last, end = tail.partition("size_t t26=v24;")
    assert loop and last and 'resize_frame(v3->frame,v3->len,"14:5");' in end
    if mode in ("bound", "both"):
        body = u.change(body, 'index_of(t13,v3->len,"8:13")', "t13")
        body = u.change(body, """nv_unsigned(t17,'+',t18,"9:21")""", "(t17+t18)")
    if mode in ("fields", "both"):
        start += "const size_t length=v3->len;\nsize_t *const words=v3->data;\n"
        body = u.change(body, "v3->len", "length", 2 if mode == "both" else 3)
        body = u.change(body, "v3->data", "words", 2)
    assert '"11:16"' in body and '"6:20"' in body
    return start + loop + body + last + end


@dataclass(frozen=True)
class Kernel:
    text: str
    mode: str

    @property
    def backend(self):
        return "llvm" if self.mode in IR else "c"

    def generate(self):
        if self.mode in IR:
            return cursor.lower(self.text, self.mode.removeprefix("ir_"))
        return self.text if self.mode == "c" else manual(self.mode)


def verify(exe, kernel):
    u.verify(exe, kernel)
    # The generated controls must report Nova locations even in the manual C copy.
    u.faults(exe, kernel if kernel.mode == "c" else u.Kernel(u.NOVA, "owner"))


def ir_sanitized(tmp, cases):
    for mode in IR:
        kernel = Kernel(u.NOVA, mode)
        ir = u.change(kernel.generate(), ") {\n", ") sanitize_address {\n")
        src, host, exe = tmp / "probe.ll", tmp / "host.c", tmp / "app"
        src.write_text(ir)
        host.write_bytes(u.DRIVER)
        sp.run(["clang", "-O2", *t.cc_flags("clang", True), host, src, "-o", exe],
               check=True, timeout=60)
        body = runtime.disassembly(exe, "fn_work")
        assert "__asan_report_load" in body and "__asan_report_store" in body
        verify(exe, kernel)
        for case in cases.values():
            for xs, ys, _ in case.samples.values():
                assert u.check(exe, xs, 2)[0] == ys
        print(mode, "IR ASan ok")


def reference(rows, seed):
    archive = t.ROOTS[t.SEEDS.index(seed)]
    previous = runtime.read(archive / "builds.csv")
    records = {(r["case"], r["tool"], r["mode"]): r for r in previous}
    assert len(records) == 54
    seen = {}
    for row in rows:
        mode = row["mode"]
        content = {k: str(v) for k, v in row.items() if k not in ("case", "ns", "tool")}
        key = ("one" if mode in IR else row["tool"], mode)
        assert seen.setdefault(key, content) == content, key
        for field in ("payload", "source", "obj", "assembly", "binary"):
            assert len(bytes.fromhex(content[field])) == 32
        assert int(content["object_bytes"]) > 0 and int(content["symbol_bytes"]) > 0
        if mode in ("c", "llvm", "owner"):
            old = records[row["case"], row["tool"], mode]
            assert all(old[k] == v for k, v in content.items()), key
    assert len(rows) == 54 and len(seen) == 14


class Factors(runtime.Scalar):
    builder = staticmethod(t.build)
    invoke = staticmethod(u.check)

    def metadata(self, cpu):
        env = runtime.environment(cpu)
        env["versions"]["gcc"] = sp.check_output(["gcc", "--version"], text=True).splitlines()[0]
        env.update(seed=self.seed, rounds=self.rounds, driver=runtime.digest(u.DRIVER),
                   flags=runtime.FLAGS, llvm=t.fingerprint(Path(os.environ["NOVA_LLVM_LIB"])),
                   owner=STAMP, host="gcc")
        return env

    def run(self, root, paths, builds):
        self.invoke = u.invoke
        super().run(root, paths, builds)
        (root / "SHA256SUMS").write_text(manifest(root))

    def replay(self, root):
        assert (root / "SHA256SUMS").read_text() == manifest(root)
        old = t.ROOTS[t.SEEDS.index(self.seed)]
        assert (root / "inputs.csv").read_bytes() == (old / "inputs.csv").read_bytes()
        meta = json.loads((root / "env.json").read_text())
        prior = json.loads((old / "env.json").read_text())
        assert all(meta[k] == prior[k] for k in ("seed", "rounds", "driver", "flags", "llvm", "host"))
        assert meta["owner"] == STAMP
        reference(runtime.read(root / "builds.csv"), self.seed)
        groups = super().replay(root)
        assert len(groups) == 1080 and sum(map(len, groups.values())) == 34560
        return groups


def manifest(root):
    return "".join(f"{t.fingerprint(root / f)}  {f}\n"
                   for f in ("env.json", "inputs.csv", "builds.csv", "timing.csv"))


def study(seed):
    presuppositions()
    kernels = {m: Kernel(u.source("c") if m == "c" else u.NOVA, m) for m in MODES}
    cases = {name: Case(kernels, dict(u.samples(f, seed)), PAIRS, verify)
             for name, f in u.TASKS.items()}
    return Factors(cases, seed, 32, u.DRIVER)


def report(data, root, verbose):
    groups = data.replay(root)
    print("seed", data.seed, "pairs", sum(map(len, groups.values())))
    print("cc A B median min max peak_B_KiB med_high max_high med_AB med_BA")
    verdicts = {}
    for cc in runtime.TOOLCHAINS:
        for a, b in PAIRS:
            cells = {key: runtime.ratios(rows) for key, rows in groups.items()
                     if (key[1], *key[-2:]) == (cc, a, b)}
            assert len(cells) == 27
            mids = [v[0] for v in cells.values()]
            high = [v[0] for key, v in cells.items() if key[0] == "high"]
            assert len(high) == 9
            numbers = (median(mids), min(mids), max(mids))
            peak = max(row[4] for key in cells for row in groups[key])
            print(cc, a, b, *(f"{v:.6f}" for v in numbers), peak,
                  *(f"{v:.6f}" for v in (median(high), max(high),
                                         median(v[4] for v in cells.values()),
                                         median(v[3] for v in cells.values()))))
            if a == b:
                noise = [(key, v[0]) for key, v in cells.items() if not 0.95 <= v[0] <= 1.05]
                print("noise", cc, len(noise), "/27", noise)
            if a in ("owner", "llvm"):
                goal = stats.gate(groups, cc, b)
                verdicts[cc, b] = goal and median(high) <= .95 and max(mids) <= 1.10
                print("candidate", cc, b, verdicts[cc, b])
    if verbose:
        print("task cc layout A B ns_A ns_B B/A [Q1,Q3] AB BA first second peak_A_KiB peak_B_KiB")
        for key, rows in sorted(groups.items()):
            stats.details(key, rows, data.cases[key[0]].samples[key[2]][2])
    return verdicts["gcc", "both"]


def main():
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true")
    action.add_argument("--sanitize", action="store_true")
    action.add_argument("--new", type=Path)
    action.add_argument("--match", action="store_true")
    parser.add_argument("--parent", type=Path, default=ROOT)
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    compiling = args.new or args.match or args.check or args.sanitize
    if not __debug__ or (args.inspect and not compiling):
        parser.error("keep assertions, use --inspect only with a build")
    if args.new:
        args.new.mkdir()
    if compiling:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
        assert t.supported(t.load_library())
    results = []
    for name, seed in zip(("first", "repeat"), t.SEEDS, strict=True):
        data = study(seed)
        root = (args.new or args.parent) / name
        if compiling:
            with TemporaryDirectory() as work:
                tmp = Path(work)
                paths, builds = data.prepare(tmp, args.sanitize, args.inspect)
                if args.sanitize:
                    assert len(builds) == 30
                    ir_sanitized(tmp, data.cases)
                    continue
                reference(builds, seed)
                if args.check:
                    continue
                if args.match:
                    runtime.match(root, builds)
                else:
                    data.run(root, paths, builds)
        results.append(report(data, root, args.details))
    if results:
        assert len(results) == 2
        print("both series GCC both", all(results))


if __name__ == "__main__":
    main()
