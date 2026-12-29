"""Static controls for the archived word compaction experiment. No timed runs."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
MODES = {
    "c11": (),
    "ir": ("--opt-ir",),
    "count": ("--opt-ir", "--ir-count"),
    "select": ("--opt-ir", "--ir-fusion", "select"),
    "keep": ("--opt-ir", "--no-ir-eliminate"),
    "ranges": ("--opt-ranges",),
}


def digest(raw):
    return sha256(raw).hexdigest()


def generate(root):
    compiler = root.parents[1] / "nova01.py"
    source = root / "usize_work.nova"
    out = {}
    for name, flags in MODES.items():
        cmd = [sys.executable, "-BS", compiler, "--library", *flags, source]
        out[name] = code = sp.check_output([*cmd, "--emit-c"], timeout=30)
        info = json.loads(sp.check_output([*cmd, "--inspect"], timeout=30))["work"]
        ir = info.get("ir", {})
        assert info["reads"] == info["writes"] == ["items"]
        assert info["may_trap"] and not info["unknown_effects"]
        if "--opt-ir" in flags:
            assert ir["index_checks_removed"] == int(name != "keep")
            assert ir["overflow_checks_removed"] == 0
        if name == "count":
            assert ir["count_sites"] == []
        if name == "select":
            assert ir["fusion"] == dict(mode="select", applied=False, reason="immutable input")
        if name == "ranges":
            assert info["range_guards"] == []
        sites = ("6:20", "8:13", "9:21", "11:16", "14:5")
        present = [s for s in sites if ('"' + s + '"').encode() in code]
        assert present == list(sites[ir.get("index_checks_removed", 0):])
        print(name, digest(code), ",".join(present), json.dumps(ir, sort_keys=True))
    assert out["c11"] == out["keep"] == out["ranges"]
    assert out["ir"] == out["count"] == out["select"] != out["c11"]
    return {k: out[k] for k in ("c11", "ir")}


def fixed_fields(root, tmp):
    output = tmp / "fixed.ll"
    cmd = [sys.executable, "-BS", "build.py", "--write", "--fixed-fields",
           "--library", "--emit-llvm", "usize_work.nova", "-o", output]
    p = sp.run(cmd, cwd=root, capture_output=True, timeout=30)
    assert (p.returncode, p.stdout, output.exists()) == (1, b"", False), p
    assert p.stderr == b"usize_work.nova: 14:5: unsupported method void\n", p
    print("fixed-fields", p.stderr.decode().strip())


def build(tmp, cc, mode, source, inspect):
    (tmp / "work.c").write_bytes(source)
    flags = ["-O2", "-fPIC", "-std=c11"]
    for cmd in (
        [cc, *flags, "-c", "work.c", "-o", "work.o"],
        ["objcopy", "-O", "binary", "--only-section=.text", "work.o", "code.bin"],
        ["gcc", *flags, "driver.c", "work.o", "-lm", "-ldl", "-lpthread", "-o", "app"],
    ):
        sp.run(cmd, cwd=tmp, check=True, timeout=60)
    obj, text, exe = [(tmp / f).read_bytes() for f in ("work.o", "code.bin", "app")]
    assert text
    print(cc, mode, len(text), digest(text), digest(obj), digest(exe))
    if inspect:
        print(sp.check_output(["objdump", "-d", "-Mintel", "--disassemble=fn_work", "app"],
                              cwd=tmp, text=True, timeout=30))
    return dict(payload=digest(source), obj=digest(obj), binary=digest(exe)), text, exe


def archive(root, source, driver, results):
    for series in ("usize_speed", "usize_repeat"):
        folder = root / series
        assert source["b4"] == (folder / "usize_b4.c").read_bytes()
        assert digest(driver) == json.loads((folder / "env.json").read_text())["driver"]
        with (folder / "builds.csv").open(newline="") as stream:
            rows = list(csv.DictReader(stream))
        for (cc, name), (fields, _, _) in results.items():
            if name == "ir":
                continue
            modes = ("owner", "counter") if name == "b4" else (name,)
            for mode in modes:
                seen = [r for r in rows if (r["tool"], r["mode"]) == (cc, mode)]
                assert sorted(r["case"] for r in seen) == ["half", "high", "low"]
                for r in seen:
                    assert all(r[k] == v for k, v in fields.items()), (series, cc, mode, fields)
        print(series, "24 builds match")


def cursor_controls(root, code):
    from llvm_backend01 import backend
    from versus_c.llvm01 import cursor

    ir = cursor.checked_graphs(code, library=True)["work"]
    plain = backend.lower(code, library=True)[0]
    assert plain == sp.check_output(
        [sys.executable, "-BS", root.parents[1] / "nova01.py", "--library",
         "--backend", "llvm", "--emit-llvm", root / "usize_work.nova"],
        timeout=30, text=True)
    proved = cursor.plan(ir)
    assert ir.ops[proved.loop].site == "5:5" and ir.ops[proved.param].type == "&mut Array<usize>"
    assert [ir.ops[i].site for i in proved.indices] == ["8:13"]
    assert [ir.ops[i].site for i in proved.increments] == ["9:21"]
    print("D93 loop=5:5 index=8:13 add=9:21")
    for mode, counts in (("llvm", (2, 2, 4)), ("fields", (2, 2, 2)),
                         ("bound", (1, 1, 3)), ("both", (1, 1, 2))):
        text = cursor.lower(code, mode)
        assert (text == plain) == (mode == "llvm")
        lengths = sum("getelementptr { { ptr," in s and s.endswith(", i32 0, i32 1")
                      and s.count("i32 ") == 2 for s in text.splitlines())
        got = (text.count("icmp uge i64"), text.count("call {i64, i1} @llvm.uadd"), lengths)
        assert got == counts, (mode, got)
        assert "noalias" not in text and "icmp eq ptr" in text and "icmp ne i64" in text
        print(mode, *got, digest(text.encode()))
    for old, new in (
        ("write + 1", "write + 2"),
        ("read < items.len", "read <= items.len"),
        ("items[write]", "items[write + 1]"),
        ("read = read + 1", "items.truncate(0)\n        read = read + 1"),
        ("items[write] = item\n            write = write + 1",
         "write = write + 1\n            items[write] = item"),
    ):
        assert code.count(old) == 1
        altered = code.replace(old, new)
        assert cursor.plan(cursor.checked_graphs(altered, library=True)["work"]) is None
        assert cursor.lower(altered, "both") == backend.lower(altered, library=True)[0]
    print("5 rejected cursor plans keep ordinary IR")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=HERE)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    root = args.root.resolve()
    sys.path.insert(0, str(root))
    import usize_compact as u

    source = generate(root)
    cursor_controls(root, u.NOVA)
    source["b4"] = (root / "usize_speed/usize_b4.c").read_bytes()
    source["c"] = u.source("c").encode()
    results = {}
    with TemporaryDirectory() as work:
        tmp = Path(work)
        fixed_fields(root, tmp)
        (tmp / "driver.c").write_bytes(u.DRIVER)
        print("compiler mode .text_bytes .text_sha256 work.o_sha256 app_sha256")
        for cc in ("gcc", "clang"):
            for name, code in source.items():
                results[cc, name] = build(tmp, cc, name, code, args.inspect)
            assert results[cc, "ir"][1:] == results[cc, "c11"][1:]
            for i in (1, 2):
                assert (results[cc, "c11"][i] == results[cc, "b4"][i]) == (cc == "clang")
    archive(root, source, u.DRIVER, results)


if __name__ == "__main__":
    main()
