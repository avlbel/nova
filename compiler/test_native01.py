"""Regression cases for checked and explicitly trusted Nova readers."""

import os
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

import test_demand01 as previous
from native01 import specialize_native
from nova01 import Compiler
from versus_c.demand.native import build

CLOCK = (build.HERE / "clock.nova").read_text()


def execute(code, driver):
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "check"
        flags = []
        if os.getenv("LANE_SANITIZE"):
            flags = [
                "-fsanitize=address,undefined",
                "-fno-sanitize-recover=all",
                "-no-pie",
            ]
        sp.run(
            ["cc", "-O2", *flags, "-x", "c", "-", "-o", exe],
            input=code + driver,
            text=True,
            check=True,
        )
        sp.run([exe], check=True, timeout=15)


class Contract(unittest.TestCase):
    def test_checked(self):
        compiler, trace = specialize_native(CLOCK, ["split"])
        self.assertEqual(trace["trusted"], [])
        self.assertEqual(trace["sites"][0]["fields"], ["minute"])
        self.assertEqual(trace["sites"][0]["target"], "parts")
        self.assertNotIn("fn_split(", compiler.done["minutes"])
        driver = """
int main(void) {
    for (size_t i=0; i<86400; ++i)
        if (fn_minutes(i) != i / 60 % 60) abort();
    if (fn_minutes(SIZE_MAX) != SIZE_MAX / 60 % 60) abort();
    return 0;
}
"""
        execute(compiler.build(library=True), driver)
        execute(Compiler(CLOCK).build(library=True), driver)

    def test_checked_rejects(self):
        for old, new in [
            ("seconds / 3600", "seconds / 0"),
            ("seconds / 3600", "seconds + 1"),
            ("m = seconds", "m = h"),
            ("if need.hour", "if need.minute"),
            ("hour: h, minute: m", "hour: m, minute: h"),
            ("return true", "return need.hour"),
            ("hour: true", "hour: false"),
            ("parts(seconds,", "parts(seconds / 2,"),
            ("s = seconds % 60", "s = seconds % 60\n        return false"),
        ]:
            with self.subTest(new=new):
                src = CLOCK.replace(old, new)
                self.assertNotEqual(src, CLOCK)
                Compiler(src).build(library=True)
                with self.assertRaises(ValueError):
                    specialize_native(src, ["split"])

    def test_escape_and_length(self):
        for expr, typ, fields, target in [
            ("rows[0]", "Clock", ["hour", "minute", "second"], "split"),
            ("rows.len", "usize", [], "parts"),
            ("rows[0].hour + rows[0].second", "usize", ["hour", "second"], "parts"),
        ]:
            src = (
                CLOCK.split("fn minutes")[0]
                + f"""
fn other() -> {typ} {{
    var rows = Array<Clock>()
    split(10, &mut rows)
    return {expr}
}}
"""
            )
            site = specialize_native(src, ["split"])[1]["sites"][0]
            self.assertEqual((site["fields"], site["target"]), (fields, target))

    def test_trust_is_explicit(self):
        for fmt in ("csv", "fixed"):
            with self.assertRaises(ValueError):
                specialize_native(build.source(fmt), ["readFlights"])
            self.assertEqual(build.compile_app(fmt)[2]["trusted"], ["readFlights"])
        with self.assertRaises(ValueError):
            specialize_native(CLOCK, ["split"], trusted=["other"])


# Exercise the exact same malformed inputs, fallback paths, and traps as #55.
class Readers(previous.Readers):
    compile_reader = staticmethod(build.compile_app)

    def test_every_mask(self):
        cases = {
            "csv": [
                previous.line() + previous.line(c4="") + previous.line(c3="30"),
                previous.line(c10="quoted,field"),
                previous.line(c17="25"),
                previous.line(c16="invalid"),
                previous.line() + b"\n",
            ],
            "fixed": [
                b"0000102013000020000300536012000000500045",
                b"0000002013000020000300536012000000500045",
                b"0000102013000020000300536012000002500045",
                b"123",
            ],
        }
        for fmt, inputs in cases.items():
            literal = ", ".join(
                '"' + "".join(f"\\{b:03o}" for b in data) + '"' for data in inputs
            )
            driver = """
int main(void) {
    const char *tests[] = { INPUTS };
    for (size_t i=0; i<sizeof tests/sizeof *tests; ++i) {
        NString text={(const uint8_t *)tests[i],strlen(tests[i])};
        Array_0_Flight full=open_Array_0_Flight(NULL,"full");
        bool valid=fn_readFlights(text,&full);
        for (unsigned k=0; k<128; ++k) {
            S_Wanted mask={k&1,k&2,k&4,k&8,k&16,k&32,k&64};
            Array_0_Flight rows=open_Array_0_Flight(NULL,"projected");
            if (fn_selected(text,&rows,mask)!=valid || rows.len!=full.len) abort();
            for (size_t j=0; j<rows.len; ++j) {
                S_Flight a=rows.data[j], b=full.data[j];
                if ((mask.f_year && a.f_year!=b.f_year) ||
                    (mask.f_month && a.f_month!=b.f_month) ||
                    (mask.f_day && a.f_day!=b.f_day) ||
                    (mask.f_number && a.f_number!=b.f_number) ||
                    (mask.f_hour && a.f_hour!=b.f_hour) ||
                    (mask.f_miles && a.f_miles!=b.f_miles) ||
                    (mask.f_minute && a.f_minute!=b.f_minute)) abort();
            }
            leave_frame(&rows.frame);
        }
        leave_frame(&full.frame);
    }
    return 0;
}
"""
            execute(build.compile_app(fmt)[0], driver.replace("INPUTS", literal))
