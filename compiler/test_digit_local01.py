"""Private closed-prefix variants must keep all checked paths unchanged."""
from pathlib import Path
import subprocess as sp
import sys
import unittest

HERE = Path(__file__).resolve().parent / "versus_c" / "digitlocal"


class LocalCount(unittest.TestCase):
    def probe(self, *args):
        p = sp.run([sys.executable, "-BS", *args], cwd=HERE, capture_output=True,
                   text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr + p.stdout)

    def test_isolation(self):
        self.probe("-c", """
from local_scan import compiler, candidate, compare
import ir01
original = candidate.digits01.lower
for task,src in compare.sources().items():
    for text,ok in ((src,True),(compare.padded(src),True),
                    (src.replace("524288","1",1),False)):
        emitted = {}
        traces = []
        for mode in ("window","mask","local","branch"):
            with compiler(mode):
                c,_ = ir01.optimize(text, compact=True, library=True, digits=True)
                emitted[mode] = c.build(library=True)
                traces.append(c.trace["work"]["digits"])
            assert original is candidate.digits01.lower
        assert all(t==traces[0] and t["applied"]==ok for t in traces)
        assert len(set(emitted.values()))==(4 if ok else 1)
        for mode,code in emitted.items():
            narrow = ok and mode in ("local","branch")
            masked = ok and mode in ("local","mask")
            assert code.count("int32_t nv_hits=0;")==int(narrow)
            assert code.count("v_count+=(size_t)nv_hits;")==int(narrow)
            assert code.count("const int32_t nv_take=")==int(masked)
            if narrow:
                assert "if (nv_pairs < " in code
                assert code.index("if (nv_pairs < ") < code.index("nv_hits=0;")
""")

    def test_shared_lowering(self):
        self.probe("-c", """
from local_scan import candidate, compare
import ir01
original = candidate.digits01.lower
src = compare.sources()["T"]

def emit(text, digits=True):
    comp, _ = ir01.optimize(text, compact=True, library=True, digits=digits)
    return comp.build(library=True)

wanted = emit(src)
calls = []
def observe(data, predicate, count, groups):
    calls.append((data, predicate, count, tuple(g.radix for g in groups)))
    raise RuntimeError("observed closed prefix")

try:
    with candidate.closed_prefix(observe):
        emit(src, digits=False)
        emit(src.replace("524288", "3"))
        assert not calls
        emit(src)
except RuntimeError as err:
    assert str(err) == "observed closed prefix"
else:
    raise AssertionError("emitter not reached")
assert len(calls) == 1
data, predicate, count, radices = calls[0]
assert data.endswith("->data") and data in predicate and count == "v_count"
assert radices == (262144, 524288)
assert candidate.digits01.lower is original and emit(src) == wanted
""")

    def test_prefix_operands(self):
        self.probe("-c", """
from dataclasses import FrozenInstanceError, fields
from unittest.mock import patch
from local_scan import candidate, compare
import ir01
prefix = candidate.digits01._Prefix
normal = prefix.emit
src = compare.sources()["T"]

def build(text, enabled=True):
    comp, _ = ir01.optimize(text, compact=True, library=True, digits=enabled)
    return comp.build(library=True)

expected = build(src)
calls = []
def replace(scan, closed_scan):
    calls.append(scan)
    assert closed_scan is None
    assert {f.name for f in fields(scan)} == {
        "data", "take", "count", "groups", "open_digit", "totals", "partial"
    }
    assert isinstance(scan.groups, tuple) and len(scan.groups) == 2
    assert isinstance(scan.totals, tuple) and isinstance(scan.partial, tuple)
    assert all(isinstance(s, str) for s in (*scan.totals, *scan.partial))
    assert scan.totals[0] == "++" + scan.count + ";"
    try:
        scan.data = "other"
    except FrozenInstanceError:
        raise RuntimeError("stopped by test")
    raise AssertionError("mutable prefix")

try:
    with patch.object(prefix, "emit", replace):
        build(src, False)
        build(src.replace("524288", "3"))
        assert not calls
        build(src)
except RuntimeError as err:
    assert str(err) == "stopped by test"
else:
    raise AssertionError("missing call")
assert len(calls) == 1 and prefix.emit is normal and build(src) == expected
""")

    def test_schedule_and_gates(self):
        self.probe("-c", """
from collections import Counter
from itertools import product
import local_report as report
from local_time import rt, experiment
with experiment():
    assert len(rt.PAIRS)==11
    refs = {(cc,t,o,a,b) for cc,t,o in product(rt.CC,rt.TASKS,rt.native.ORDERS)
            for a,b in rt.PAIRS}
    for seed in rt.SEEDS:
        runs = Counter(tuple(row[k] for k in ("cc","task","order","app","ref","flip"))
                       for row in rt.schedule(seed))
        assert runs=={(*key,i):16 for key in refs for i in (0,1)}
    old = {key:(.90 if key[3]!=key[4] else 1., 32768, 1) for key in refs}
    other = old.copy()
    other["gcc","S","random","local","local"] = 1., 32768, 32769
    assert not report.gates("gcc","S",[old,other])["pass_peak"]
    bad = old.copy()
    for cc,t,ref,target in (("gcc","S","mask","pass_mask"), ("clang","T","window","pass_window")):
        key = cc,t,"grouped","local",ref
        result = report.gates(cc,t,[old,old])
        assert not result["noisy"] and result[target] and result["pass_peak"]
        bad[key] = .901, 32769, 1
        bad[cc,t,"random","c","c"] = 1.051, 5, 5
        result = report.gates(cc,t,[old,bad])
        assert result["noisy"]==1 and not result[target] and not result["pass_peak"]
""")

    def test_shape(self):
        self.probe("-c", """
from verify_local import experiment, previous, local_scan
for mode in ("local","branch","mask"):
    with experiment(mode):
        for text in local_scan.compare.sources().values():
            previous.pair(text)
            previous.pair(text.replace("524288","1",1))
""")

    def test_external_controls(self):
        self.probe("check_languages.py")

    def test_local_owner(self):
        self.probe("-c", """
from caller import program, variants, SMALL, judge, suite, patch
for task, bases in SMALL.items():
    text = program(task, bases)
    emitted = dict(variants(text, bases))
    assert len(set(emitted.values())) == 5
    with patch.dict(judge.BASES, {task:bases}):
        probes, counts = suite(task, text, True)
    assert len(probes)==2+4*len(bases)
    assert counts["first"]==counts["second"] and counts["stack"]==1
""")

    def test_saved_local(self):
        self.probe("local_report.py")

    def test_external_replay(self):
        self.probe("languages.py")
