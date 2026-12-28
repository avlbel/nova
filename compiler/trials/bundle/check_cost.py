"""Small synthetic terminal histories and exact price controls. No compiler or tokenizer needed."""
from contextlib import redirect_stdout
from fractions import Fraction
from io import StringIO
import unittest

from cases import assignments
import cost
import terminal


def setup(series):
    return next(s for s in assignments().values() if s["series"] == series)


def history(session, *steps):
    steps = [(["card"], terminal.card("E", session)), *steps]
    return [dict(task="E", args=args, text=text, start_ns=20*i+1, end_ns=20*i+4)
            for i, (args, text) in enumerate(steps)]


def count(text):
    return len(text)+1  # Charge separately even for identical arguments and replies.


def tokens(rows):
    return sum(len(" ".join(r["args"]))+len(r["text"])+2 for r in rows)


OK = "статус 0"
ERROR = '{"code":"name"}'
BATCH = OK+"\n0\n0\n"+ERROR+"\n0\n0\n0\n"+ERROR+"\n0"
FIRST = (["first", "aN=i"], "отказов B4 2")
FINAL = (["final", "same"], terminal.DONE)


class TerminalTests(unittest.TestCase):
    def test_batch_and_first_repair(self):
        session = setup(True)
        log = history(session, (["read", "a", "b"], "two"), (["check", "all"], BATCH),
                      FIRST, (["read", "a"], "one"), (["check", "all"], OK+"\n0"*8),
                      (["check", "b"], terminal.DENIED), FINAL)
        r = cost.charge(session, "E", log, count, dict(repaired_first=1, repaired_final=1))
        self.assertEqual(r["total"], tokens(log))
        self.assertEqual(r["charged"], tokens(log) + cost.preparation("E", count)["total"])
        self.assertEqual(r["check_all_tokens"], tokens([log[2], log[5]]))
        self.assertEqual(r["denied_tokens"], tokens(log[6:7]))
        self.assertEqual(r["read_tokens"], tokens([log[1], log[4]]))
        self.assertGreater(r["series_card_extra"], 0)
        self.assertEqual((r["read_files"], r["read_unique"]), (3, 2))
        self.assertEqual((r["check_files"], r["check_unique"], r["check_all"]), (16, 8, 2))
        self.assertEqual((r["commands"], r["denied"], r["diagnostics"]), (8, 1, 2))
        self.assertEqual((r["elapsed_ns"], r["service_ns"]), (140, 24))
        self.assertEqual((r["signal_ns"], r["diagnostic_ns"], r["repair_ns"]), (40, 40, 60))
        self.assertEqual(r["diagnostic_tokens"], tokens(log[:3]))
        self.assertEqual(r["repair_charged"], tokens(log[:4]) + r["preparation"])

    def test_signal_before_explicit_diagnostic(self):
        session = setup(False)
        log = history(session, (["check", "all"], terminal.DENIED),
                      (["check", "a"], OK), FIRST,
                      (["check", "a"], "статус 2\n"+ERROR),
                      (["final", "aN=cur"], terminal.DONE))
        r = cost.charge(session, "E", log, count, dict(repaired_first=0, repaired_final=1))
        self.assertEqual((r["check_files"], r["check_unique"], r["check_all"]), (2,1,0))
        self.assertEqual((r["signal_commands"], r["diagnostic_commands"]), (4,5))
        self.assertEqual(r["repair_tokens"], tokens(log))
        self.assertEqual((r["form_errors"], r["changed_patch"]), (0,1))

    def test_absence_and_failed_forms(self):
        session = setup(False)
        invalid = (["first", "bad"], "ошибка формы формат или повтор метки")
        for payload, errors in (("same", 1), ("bad", 2)):
            log = history(session, invalid, (["final", payload], terminal.DONE))
            r = cost.charge(session, "E", log, count)
            self.assertEqual((r["submissions"], r["form_errors"]), (2, errors))
            self.assertEqual((r["signal_ns"], r["diagnostic_ns"], r["repair_ns"]), ("","",""))
        log = history(session, (["first", "aN=cur"], "отказов B4 0"), FINAL)
        r = cost.charge(session, "E", log, count)
        self.assertEqual((r["signal_tokens"], r["elapsed_ns"]), ("",40))
        partial = cost.charge(session, "E", log[:-1], count)
        self.assertEqual((partial["elapsed_ns"], partial["total"]), ("",tokens(log[:-1])))

    def test_bad_history(self):
        session = setup(False)
        with self.assertRaises(AssertionError):
            cost.charge(session, "E", history(session, (["check", "all"], BATCH)), count)
        log = history(session, FIRST)
        log[-1]["start_ns"] = log[0]["end_ns"]-1
        with self.assertRaises(AssertionError):
            cost.charge(session, "E", log, count)


class Prices(unittest.TestCase):
    def test_price_and_thresholds(self):
        rows = [dict(series=series, task="E", first=i==0, final=i!=2, program=i if i<2 else -1,
                     charged=price, preparation=10, total=price-10)
                for series, price in enumerate((100, 95)) for i in range(3)]
        results = {("b4","E",0):(1.10,32768), ("b4","E",1):(1.25,1)}
        a, b = [cost.arm(rows, flag, results, "b4", 1.10) for flag in (0,1)]
        self.assertEqual((a["wins"], a["price"], a["raw"], a["shared"]), (1,300,270,275))
        self.assertEqual(cost.comparison(a,b), (Fraction(1,20),"yes"))
        for key in ("first", "final", "wins"):
            self.assertEqual(cost.comparison(a, dict(b, **{key: 0}))[1],
                             "n/a" if key=="wins" else "no")
        self.assertEqual(cost.arm(rows, 0, results, "b4", 1.25)["price"], 150)
        results["b4","E",0] = (1.10,32769)
        self.assertIsNone(cost.arm(rows, 0, results, "b4", 1.10)["price"])
        self.assertEqual(cost.arm(rows, 0)["wins"], 2)

    def test_tables(self):
        rows = []
        for series in (0,1):
            session = setup(series)
            log = history(session, FIRST, FINAL)
            r = cost.charge(session, "E", log, count)
            for p in (0,1):
                rows.append(dict(r, series=series, task="E", pair=p, first=0, final=1, program=0))
        for results in (None, {(mode,"E",0):(1.0,1) for mode in ("b4","nova")}):
            stream = StringIO()
            with redirect_stdout(stream):
                cost.report(rows, results)
            text = stream.getvalue()
            self.assertIn("correct n/a ER -", text)
            self.assertEqual("reaches_5pct_with_counts" in text, results is not None)
            self.assertEqual("b4 1.10 ER 0" in text, results is not None)
            self.assertEqual("nova 2.00 ER 1" in text, results is not None)


if __name__ == "__main__":
    unittest.main()
