"""Independent, interactive comparison with fresh library invocations."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import host
import let_cli
import let_host
import let_sequence
import pipe_lab
import snapshot_cli
import snapshot_ref

HERE = Path(__file__).resolve().parent


def setup(folder, key):
    if key == "clone":
        host.build(folder, None)
        return HERE / "edits.py"
    let_host.build(folder, key)
    for name in ("edits.py", "series.py"):
        (folder / name).write_bytes((HERE / name).read_bytes())
    return folder / "edits.py"


def restore(value):
    if value is None:
        return b""
    if isinstance(value, dict):
        return (json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n").encode()
    assert isinstance(value, str)
    return value.encode()


def send(proc, flags):
    request = [flags[0].removeprefix("--"), *(s for s in flags[1:] if s != "--compact-json")]
    proc.stdin.write((" ".join(request) + "\n").encode())
    proc.stdin.flush()
    line = proc.stdout.readline()
    assert line.endswith(b"\n"), (request, line[:120])
    data = json.loads(line)
    assert list(data) == ["status", "stdout", "stderr"]
    assert type(data["status"]) is int and data["status"] in (0, 1)
    if flags[0] == "--inspect" and data["stdout"] is not None:
        assert isinstance(data["stdout"], dict)
    return data["status"], restore(data["stdout"]), restore(data["stderr"])


def interactive(folder, script, env, requests):
    digest = sha256()
    path = folder / "sample.nova"
    for start in range(0, len(requests), 32):
        chunk = requests[start:start + 32]
        with sp.Popen([sys.executable, "-S", script, path.name], cwd=folder, env=env,
                      stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE) as proc:
            try:
                for i, (body, flags, expected) in enumerate(chunk):
                    if body is None:
                        path.unlink(missing_ok=True)
                    else:
                        path.write_bytes(body)
                        os.utime(path, ns=(1700000000000000000,) * 2)
                    actual = send(proc, flags)
                    assert actual == expected, (start+i, flags, expected[0], actual[0])
                    digest.update(bytes([actual[0]]))
                    for stream in actual[1:]:
                        digest.update(len(stream).to_bytes(8, "little"))
                        digest.update(stream)
                if len(chunk) == 32:
                    assert proc.wait(timeout=10) == 0
                proc.stdin.close()
                assert proc.wait(timeout=10) == 0 and not proc.stdout.read() and not proc.stderr.read()
            finally:
                if proc.poll() is None:
                    proc.kill()
    return digest.hexdigest()


def edge(folder, script, env):
    path = folder / "sample.nova"
    valid = b"fn read()->i32{return 1}"
    checks = [
        (None, ("--check",)), (valid, ("--check", "--opt-ir")),
        (b"\xff", ("--check",)), (valid, ("--inspect", "--compact-json")),
        (b"fn read(){missing()}", ("--inspect", "--compact-json", "--partial")),
        (valid, ("--emit-c", "--opt-ir")),
    ]
    requests = []
    for body, flags in checks:
        if body is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(body)
        direct = sp.run([sys.executable, "-S", "nova01.py", "--library", *flags,
                         "--diagnostics=json", "--", path.name], cwd=folder,
                        capture_output=True, env=env, timeout=30)
        assert direct.returncode == int(body in (None, b"\xff", b"fn read(){missing()}"))
        requests.append((body, flags, (direct.returncode, direct.stdout, direct.stderr)))
    return interactive(folder, script, env, requests)


def check(root, smoke):
    env = dict(os.environ, PYTHONHASHSEED="0", LC_ALL="C")
    _, cases = pipe_lab.corpus()
    reference = baseline = None
    for key in (("clone",) if smoke else ("clone", "gcc", "clang")):
        folder = root / key
        script = setup(folder, key)
        results = let_sequence.fresh(folder, env, cases, reference)
        if reference is None:
            reference = results
        requests = [(text.encode(), flags, answer) for (text, flags, _), answer in
                    zip(cases, results, strict=True)]
        print(key, len(requests), "cases", interactive(folder, script, env, requests), flush=True)
        print(key, "edge", edge(folder, script, env), flush=True)
        if smoke:
            continue
        requests = []
        counts = Counter()
        for _, body in snapshot_ref.files(let_cli.BASE, 129):
            (folder / "sample.nova").write_text(body)
            for flags in (("--check",), ("--inspect", "--compact-json")):
                code, status, out, err = snapshot_cli.execute(folder, flags, env)
                counts[code] += 1
                requests.append((body.encode(), flags, (status, out, err)))
        if baseline is None:
            baseline = requests
        assert baseline == requests
        print(key, "corpus", len(requests), sorted(counts.items()),
              interactive(folder, script, env, requests), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser(description=__doc__)
    opt.add_argument("--smoke", action="store_true")
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.smoke)
