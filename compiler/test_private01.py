"""An internal raw-data helper keeps the typed boundary and shared reads."""

import subprocess as sp
import tempfile
import unittest
from pathlib import Path

from versus_c.records.bench import source, CALLS
from versus_c.records.fieldpass import Carry
from versus_c.records.privatepass import Private, Shared, Inline


class PrivateTests(unittest.TestCase):
    def test_isolated_specialization(self):
        for task in CALLS:
            for changed in (False, True):
                text = source(task, changed)
                old = Carry(text)
                orig = old.build(True)
                for cls in (Private, Shared, Inline):
                    c = cls(text)
                    code = c.build(True)
                    self.assertEqual(c.info, old.info)
                    self.assertEqual(task == "telemetry", code != orig)
                    self.assertEqual(task == "telemetry", bool(c.helpers))
                    if c.helpers:
                        h = c.helpers["run"]
                        self.assertEqual(
                            h.count("restrict "), 0 if cls is Shared else 3
                        )
                        self.assertNotIn("restrict data_xs", h)
                        self.assertEqual("noinline" in h, cls is not Inline)
                        self.assertIn("if (!v_xs->len) return 0;", c.done["run"])
                        self.assertIn(orig.split("return v_i;\n}", 1)[-1], code)

    def test_refusals(self):
        text = source("telemetry")
        for a, b in (
            ("i = i + 1", "i = i + 2"),
            ("rack(rows[i].line)", "rack(rows[i].amplitude)"),
            ("v / 16", "v / (v % 17)"),
        ):
            self.assertIn(a, text)
            c = Private(text.replace(a, b))
            self.assertNotIn("internal_", c.build(True))
            self.assertFalse(c.helpers)

    def test_same_input_four_times(self):
        text = (
            source("telemetry")
            .replace("run(", "process(")
            .replace(
                "line: channel, amplitude: power", "amplitude: power, line: channel"
            )
        )
        c = Private(text)
        code = c.build(True)
        self.assertIn("internal_process(", code)
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "test"
            sp.run(
                ["cc", "-O3", "-std=c11", "-x", "c", "-", "-o", str(exe)],
                input=code + SHARED,
                text=True,
                check=True,
            )
            sp.run([str(exe)], check=True)


SHARED = """
int main(void){
    size_t input[257], a[257], b[257];
    S_Record v[257];
    Array_0_usize src={0}, left={0}, right={0};
    Array_0_Record rows={0};
    if (fn_process(&src,&src,&src,&src,&rows,&left,&right)) return 1;
    for(size_t i=0;i<257;++i) input[i]=SIZE_MAX-i*171;
    src.data=input; rows.data=v; left.data=a; right.data=b;
    rows.len=src.len=left.len=right.len=257;
    if (fn_process(&src,&src,&src,&src,&rows,&left,&right)!=257) return 2;
    for(size_t i=0;i<257;++i){
        size_t x=SIZE_MAX-i*171, power=(x%4096)*(x%256), line=65*(x%64);
        if(input[i]!=x || v[i].f_line!=line || v[i].f_amplitude!=power ||
           a[i]!=power/1024 || b[i]!=line/16) return 3;
    }
    return 0;
}
"""
