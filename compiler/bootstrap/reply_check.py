"""Lossless inspection on new inputs, including partial results and failures."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

import host
from series_check import invoke, parse, single
import wide_check

BASE = "365d91e1a26321f841738f752aafb807c43fa68e"
HERE = Path(__file__).resolve().parent
ENV = dict(os.environ, PYTHONHASHSEED="0")
MODES = ("inspect", "inspect-json")
SIZES = ("small", "calls", "store", "errors")
STREAMS = ("stdout", "stderr")


def texts():
    for group in SIZES:
        for i in range(32):
            path = ("src/", "рабочие файлы/", "-", "dir/sub/")[i % 4] + f"{group}_{i}.nova"
            if group == "small":
                doc = f"fn read_{i}(x:usize)->usize{{return x+{i}}}"
            elif group == "calls":
                body = [f"fn start_{i}(x:usize)->usize{{return x}}"]
                prev = f"start_{i}"
                for j in range(3 + i % 9):
                    key = f"step_{i}_{j}"
                    body.append(f"fn {key}(v:usize)->usize{{return {prev}(v)+{j}}}")
                    prev = key
                doc = "\n".join(reversed(body))
            elif group == "store":
                doc = f"""entity Log{i} {{
 key:usize
 value:i32
}}
fn value_{i}(log:&Store<Log{i}>,key:Log{i}?)->i32{{
 if let hit=log[key] && hit.value>{i}{{return hit.value}}
 return 0
}}"""
            else:
                problem = ("return gone(x)", "return true", "return x+",
                           "let z=x\nlet z=y\nreturn z")[i % 4]
                doc = f"""fn use_{i}(x:i32)->i32{{
 {problem}
}}
fn independent_{i}()->i32{{return {i}}}
fn later_{i}()->bool{{return absent()}}"""
            yield group, path, doc + "\n"


def install(root, lab=None):
    before = root / "before"
    wide_check.baseline(before, BASE)
    old = sp.check_output(["git", "-C", HERE, "show", f"{BASE}:compiler/bootstrap/series.py"])
    (before / "series.py").write_bytes(old)
    after = root / "after"
    if lab:
        shutil.copytree(lab, after, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        host.build(after, None)
        shutil.copyfile(HERE / "series.py", after / "series.py")
    for folder in (before, after):
        for _, name, doc in texts():
            path = folder / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(doc)
    return before, after


def groups():
    files = list(texts())
    assert len({doc for _, _, doc in files}) == len(files) == 128
    return {k: [name for group, name, _ in files if group == k] for k in SIZES}


def restore(value, stream):
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    assert isinstance(value, dict)
    fmt = dict(indent=2) if stream == "stdout" else dict(separators=(",", ":"))
    return json.dumps(value, **fmt) + "\n"


def decode(data, nested):
    rows = parse(data)
    if nested:
        for row in rows:
            for stream in STREAMS:
                row[stream] = restore(row[stream], stream)
    return rows


def direct(folder, name, extra=(), compact=False):
    args = single("inspect", name)
    args[1:1] = [*extra, *(["--compact-json"] if compact else [])]
    p = invoke(folder, ENV, args)
    assert p.returncode in (0, 1) and b"Traceback" not in p.stderr, (name, p.stderr[-300:])
    out = p.stdout.decode()
    if compact and out:
        assert len(out.splitlines()) == 1
        value = json.loads(out)
        assert isinstance(value, dict)
        if "--focus" not in extra:
            out = restore(value, "stdout")
    return dict(source=name, status=p.returncode, stdout=out, stderr=p.stderr.decode()), p, args


def packet(folder, names, nested=False):
    args = ["series.py", MODES[nested], *names]
    p = invoke(folder, ENV, args)
    assert p.returncode == 0 and not p.stderr, p.stderr[-300:]
    rows = decode(p.stdout, nested)
    assert [r["source"] for r in rows] == names
    return rows, p, args


def check(before, after):
    digest, counts = sha256(), Counter()
    refs = {}
    for group, paths in groups().items():
        for name in paths:
            expected = direct(before, name)[0]
            assert direct(after, name)[0] == direct(after, name, compact=True)[0] == expected
            refs[name] = expected
            assert expected["status"] == int(group == "errors"), (name, expected["stderr"])
            code = json.loads(expected["stderr"])["code"] if expected["status"] else "ok"
            counts[code] += 1
        for start in range(0, len(paths), 8):
            names = paths[start:start + 8]
            rows = [refs[name] for name in names]
            assert packet(before, names)[0] == packet(after, names)[0] == packet(after, names, True)[0] == rows
            digest.update(json.dumps(rows).encode())
    print("new", len(refs), dict(sorted(counts.items())), digest.hexdigest(), flush=True)
    names = list(refs)
    for n in (1, 16):
        for missing in ("нет файла 🙂", "x\ny", "--check"):
            take = ([names[0], missing, names[0], names[-1]] * 4)[:n]
            expected = [direct(before, k)[0] for k in take]
            assert packet(after, take, True)[0] == packet(after, take)[0] == expected
    for bad in ([], [names[0]] * 17):
        p = invoke(after, ENV, ["series.py", "inspect-json", *bad])
        assert p.returncode == 2 and not p.stdout
    for flag in ("--check", "--emit-c", "--emit-llvm", "--object"):
        p = invoke(after, ENV, ["nova01.py", flag, "--compact-json", "-o", "unused", names[0]])
        assert p.returncode == 2 and not p.stdout and not (after / "unused").exists()
    for name, flags in ((names[0], ("--backend", "llvm")), (names[32], ("--opt-ir",)),
                        (names[64], ("--store-layout",)), (names[0], ("--partial",)),
                        (names[96], ("--partial",)), (names[96], ("--partial", "--focus", "use_0")),
                        (names[96], ("--partial", "--focus", "independent_0"))):
        ref = direct(before, name, flags)[0]
        got = direct(after, name, flags, True)[0]
        assert got == direct(after, name, flags)[0] == ref, (name, flags)
        assert got["stdout"] and got["status"] == int(name == names[96]), got["stderr"]
        if got["status"]:
            data = json.loads(got["stdout"])
            assert data["status"] == "unknown"
            if "independent_0" not in flags:
                assert data["unknown"]["use_0"]["unknown_effects"] is True
    for extra in ([], ["--backend", "llvm"]):
        expected = direct(before, names[0], extra)[0]
        cmd = ["nova01.py", "--library", "--inspect", "--compact-json", *extra,
               "-o", "out", "--", names[0]]
        p = invoke(after, ENV, cmd)
        assert p.returncode == 0 and not p.stdout and not p.stderr
        text = (after / "out").read_text()
        assert len(text.splitlines()) == 1 and restore(json.loads(text), "stdout") == expected["stdout"]
    print("boundaries 1 16 refused 0 17 invalid 4 flags 7 files 2")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--lab", type=Path)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(*install(Path(work), args.lab))
