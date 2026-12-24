"""Cross-process checks for the bounded batch experiment."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import errno
import json
import os
import select
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
from time import monotonic, sleep

import guard_cases as cases
import guard_cli as cli
from series import LIMIT

HERE = Path(__file__).resolve().parent
KEYS = ("python", *cli.NEW)
MODES = ("check", "inspect")
SCRIPT = "series.py"


def install(root):
    envs = cli.install(root, KEYS)
    for key in KEYS:
        shutil.copyfile(HERE / SCRIPT, root / key / SCRIPT)
    return envs


def single(mode, name):
    return ["nova01.py", "--library", "--" + mode, "--diagnostics=json", "--", name]


def invoke(folder, env, args):
    return sp.run([sys.executable, "-S", *args], cwd=folder, env=env,
                  capture_output=True, timeout=90)


def reference(folder, env, mode, name):
    result = invoke(folder, env, single(mode, name))
    assert result.returncode in (0, 1), result.stderr[-400:]
    if result.returncode:
        assert result.stderr and not result.stdout and b"Traceback" not in result.stderr
    else:
        assert not result.stderr and bool(result.stdout) == (mode == "inspect")
    return dict(source=name, status=result.returncode, stdout=result.stdout.decode(),
                stderr=result.stderr.decode())


def parse(data):
    lines = data.splitlines(keepends=True)
    assert all(line.endswith(b"\n") for line in lines)
    values = [json.loads(line) for line in lines]
    for v in values:
        assert set(v) == {"source", "status", "stdout", "stderr"}
        assert type(v["status"]) is int and v["status"] in (0, 1)
    return values


def compare(folder, env, mode, names, expected, script=SCRIPT):
    assert names
    for start in range(0, len(names), LIMIT):
        paths = names[start:start + LIMIT]
        run = invoke(folder, env, [script, mode, *paths])
        assert run.returncode == 0 and not run.stderr, (paths, run.stderr[-400:])
        for name, row in zip(paths, parse(run.stdout), strict=True):
            assert row == expected[name], (script, mode, name, row["stderr"][:240],
                                           expected[name]["stderr"][:240])


def lifetime(folder):
    script = folder / "lifetime.py"
    source = (folder / SCRIPT).read_text()
    hook = "    import nova01\n"
    marker = "            sys.argv = original\n"
    assert source.count(hook) == source.count(marker) == 1
    script.write_text(source.replace(hook, hook + """
    import gc, weakref
    seen = []
    init = nova01.Compiler.__init__
    def start(self, *args, **kwargs):
        seen.append(weakref.ref(self))
        init(self, *args, **kwargs)
    nova01.Compiler.__init__ = start
""").replace(marker, marker + """
        assert len(seen) == 1
        gc.collect()
        assert seen.pop()() is None
"""))
    return script.name


def controls(folder, env):
    sample = b"fn again()->i32{return 5}"
    files = {
        "empty": b"", "a": sample, "b": b"fn again()->bool{return true}",
        "broken": b"fn again(", "wrong": b"fn again()->i32{return false}",
        "outside": next(cases.excluded()).encode(), "not text": b"\xff",
        "тест 1": "// 🙂\r\n".encode() + sample + b"\r\n",
        "-o": sample, "--emit-c": sample,
    }
    for n in (16, 128, 256, 512, 1024, 2048):
        files[f"depth{n}"] = b"fn d()->i32{return " + b"(" * n + b"1" + b")" * n + b"}"
    for name, data in files.items():
        (folder / name).write_bytes(data)
    for args in ([], ["check"], ["inspect", *(["a"] * (LIMIT + 1))], ["--emit-c", "a"]):
        run = invoke(folder, env, [SCRIPT, *args])
        assert run.returncode == 2 and not run.stdout
    paths = [*files, "missing", "a", "broken", "a", "b", "wrong", "b", "a"]
    probe = lifetime(folder)
    for mode in MODES:
        refs = {p: reference(folder, env, mode, p) for p in dict.fromkeys(paths)}
        assert refs["broken"]["status"] == refs["wrong"]["status"] == 1
        assert refs["a"]["status"] == refs["b"]["status"] == 0
        for seq in (paths, paths[::-1], ["a"], ["-o", "missing", "--emit-c", "a"]):
            compare(folder, env, mode, seq, refs)
        compare(folder, env, mode, ["a", "b", "wrong", "outside", "broken", "empty",
                                     "тест 1", "a"] * 2, refs, probe)
    assert all((folder / name).read_bytes() == data for name, data in files.items())
    assert not (folder / "missing").exists() and not (folder / "a.out").exists()
    # Read the first flushed result before changing the repeated input.
    # A FIFO as the second file prevents reading the third too early.
    os.mkfifo(folder / "gate")
    args = [sys.executable, "-S", SCRIPT, "inspect", "a", "gate", "a"]
    with sp.Popen(args, cwd=folder, env=env, stdout=sp.PIPE, stderr=sp.PIPE) as p:
        try:
            assert select.select([p.stdout], [], [], 10)[0]
            assert parse(p.stdout.readline()) == [refs["a"]]
            (folder / "a").write_bytes(files["wrong"])
            deadline = monotonic() + 10
            while True:
                try:
                    fd = os.open(folder / "gate", os.O_WRONLY | os.O_NONBLOCK)
                except OSError as exc:
                    if exc.errno != errno.ENXIO or p.poll() is not None or monotonic() > deadline:
                        raise
                    sleep(0.01)
                else:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(sample)
                    break
            rest, err = p.communicate(timeout=30)
        except BaseException:
            p.kill()
            raise
        assert p.returncode == 0 and not err
        assert parse(rest) == [dict(refs["a"], source="gate"), reference(folder, env, "inspect", "a")]
    print("controls", folder.name, "ok", flush=True)


def corpus(root, envs):
    names, expected = [], {}
    for i, (row, text) in enumerate(cases.files()):
        name = f"doc{i}.nova"
        for key in KEYS:
            (root / key / name).write_bytes(text.encode())
        names.append(name)
        expected[name] = row["compiler"]
    assert len(names) == 120
    for mode in MODES:
        for key in KEYS:
            folder, env = root / key, envs[key]
            refs = {n: reference(folder, env, mode, n) for n in names}
            codes = {n: json.loads(row["stderr"])["code"] if row["status"] else "ok"
                     for n, row in refs.items()}
            assert codes == expected
            if key == "python":
                stock = refs
            else:
                assert refs == stock
            for paths in (names, names[::-1]):
                compare(folder, env, mode, paths, refs)
            digest = sha256(json.dumps(refs).encode()).hexdigest()
            print(mode, key, dict(sorted(Counter(codes.values()).items())), digest, flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("--smoke", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        if args.smoke:
            envs = cli.install(root, ("python",))
            shutil.copyfile(HERE / SCRIPT, root / "python" / SCRIPT)
        else:
            envs = install(root)
        for key, env in envs.items():
            controls(root / key, env)
        if not args.smoke:
            corpus(root, envs)
