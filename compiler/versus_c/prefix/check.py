"""Refusal, artifact identity and guarded execution for the structural prototype."""
import argparse
import csv
from hashlib import sha256
from pathlib import Path
import subprocess as sp
import tempfile

from proof import Maps, lower
from avx import AVX, New
from guard import ADAPTER, MAX, bc, exercise, vectors
from loops import OPTIONS, PIE, ROOT, Variant, fixture
from ir01 import optimize

KNOWN = {"invoice": Variant("invoice", "prefix32"), "rgb": Variant("rgb", "prefix32"),
         "level": New("level", "prefix32"), "hours": New("hours", "prefix32")}
CASES = {"zero": "(x % 97) / 5 + 70 / x",
         "overflow": "(x % 97) / 5 + (x + 1)",
         "before": "((x + 1) % 4294967296) / 3",
         "max": "(x % 4294967296) / 4294967295",
         "large": "(x % 4294967297) / 3",
         "divisor": "(x % 4294967296) / 4294967296"}


def formula(expr):
    return fixture("overflow").replace("x + 1", expr)


def reference(text):
    return optimize(text, compact=True, library=True)[0].build(True)


def check():
    for kernel in KNOWN.values():
        unit, report = lower(kernel.text)
        assert report["work"]["applied"] and unit == kernel.generate()
    text = KNOWN["invoice"].text
    base, graphs = optimize(text, compact=True, library=True)
    obj = Maps(text, compact=True, _parsed=base.program)
    obj.prepare(dict(work=graphs["charge"], charge=graphs["work"]))
    assert obj.decisions["work"] == dict(applied=False, reason="revision")
    _, other = optimize(text.replace("100", "123"), compact=True, library=True)
    obj.prepare(other)
    assert obj.decisions["work"] == dict(applied=False, reason="revision")
    for new in (text.replace("charge", "price_of").replace("work", "process"),
                text.replace("a: &Array<usize>, out: &mut Array<usize>",
                             "out: &mut Array<usize>, a: &Array<usize>")):
        unit, report = lower(new)
        assert list(report.values())[-1]["applied"]
        assert "size_t limit" in unit
    rejects = [
        text.replace("i < a.len", "i < out.len"),
        text.replace("i < a.len", "i <= a.len"),
        text.replace("i: usize = 0", "i: usize = 1"),
        text.replace("i + 1", "i + 2"),
        text.replace("return i\n", "return 0\n"),
        text.replace("out[i]", "out[i+1]"),
        text.replace("charge(a[i])", "charge(a[0])"),
        text.replace("charge(a[i])", "charge(out[i])"),
        text.replace("i = i + 1", "if i == 3 { break }\n        i = i + 1"),
        text + "fn other(y:usize)->usize { return charge(y) }\n",
        fixture("branch"), formula("x / 7"), formula("x % 71"),
        formula("(x % 71) / 4"), formula("(x % 71) / x"), formula("(x % 71) / 0"),
        formula(CASES["large"]), formula(CASES["divisor"]),
        formula("(x % 71) / 4294967297"),
        formula("(x % 71) / 5").replace("return (x % 71) /", "var y:usize = 1\ny = x\nreturn y /"),
    ]
    for source in rejects:
        unit, report = lower(source)
        assert not report["work"]["applied"] and unit == reference(source), (source, report)
    print("known", len(KNOWN), "renamed or reordered", 2, "rejected", len(rejects))


def match(tmp):
    count = 0
    for name in ("base", "tuned", "avx", "haswell"):
        flags = {"base": PIE, "avx": AVX}.get(name, OPTIONS)
        for series in ("1", "2"):
            with (ROOT / (name + series) / "builds.csv").open() as manifest:
                for row in csv.DictReader(manifest):
                    if row["mode"] != "prefix32":
                        continue
                    unit, _ = lower(KNOWN[row["case"]].text)
                    assert sha256(unit.encode()).hexdigest() == row["payload"]
                    (tmp / "work.c").write_text(unit)
                    sp.run([row["tool"], *flags, "-std=c11", "-c", "work.c", "-o", "work.o"],
                           check=True, cwd=tmp, timeout=60)
                    assert sha256((tmp / "work.o").read_bytes()).hexdigest() == row["obj"]
                    count += 1
    assert count == 40
    print("matched objects", count)


def observe(task, xs, ys):
    for i, x in enumerate(xs):
        if task == "zero" and x == 0:
            return b"1:51: Nova trap: zero divisor\n"
        if task == "before" and x == MAX:
            return b"1:38: Nova trap: overflow\n"
        if task == "overflow" and x == MAX:
            return b"1:52: Nova trap: overflow\n"
        if i >= len(ys):
            return b"6:9: Nova trap: index out of range\n"
        if task == "before":
            ys[i] = ((x + 1) & 0xFFFFFFFF) // 3
        elif task == "max":
            ys[i] = int((x & 0xFFFFFFFF) == 0xFFFFFFFF)
        elif task == "large":
            ys[i] = x % 4294967297 // 3
        elif task == "divisor":
            ys[i] = 0
        elif task == "zero":
            ys[i] = x % 97 // 5 + 70 // x
        else:
            assert task == "overflow"
            ys[i] = x % 97 // 5 + x + 1
    return None


def faults(tmp, san):
    adapter = tmp / "adapter.c"
    adapter.write_text(ADAPTER)
    src, obj = tmp / "unit.c", tmp / "unit.o"
    for cc in ("gcc", "clang"):
        bc.build_c(cc, "-fPIE", "-c", adapter, "-o", tmp / "adapter.o")
        for task, expr in CASES.items():
            source = formula(expr)
            unit, report = lower(source)
            assert report["work"]["applied"] == (task in ("max", "overflow", "zero", "before"))
            data = vectors(task, observe)
            for phase, code in (("normal", reference(source)), ("proof", unit)):
                src.write_text(code + bc.ASSERTS)
                bc.build_c(cc, *OPTIONS, "-Dfn_work=fn_transfer", "-c", src,
                           "-o", tmp / "transfer.o", san=san)
                bc.build_c(cc, "-r", tmp / "adapter.o", tmp / "transfer.o", "-o", obj)
                exercise(tmp, obj, cc, (cc, task, phase), data, san)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sanitize", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    check()
    with tempfile.TemporaryDirectory() as work:
        if not args.sanitize:
            match(Path(work))
        faults(Path(work), args.sanitize)
