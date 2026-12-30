"""Reference calls and one-shot Linux client for the private B4 pipe study."""

import fcntl
from hashlib import sha256
import os
from pathlib import Path
import signal
from struct import pack
import subprocess as sp
import sys

import host
import let_host
import let_sequence as seq
import let_warm
import node_study

HERE = Path(__file__).resolve().parent
CLIENT = HERE / "pipe_client.c"
CHILD = HERE / "pipe_child.py"
KEYS = ("python", "gcc", "clang")
SIZES = (1, 2, 4, 8, 16, 32)
TRACES = {
    "short": [0, 3, 2, 5, 7, 8, 10, 0, 11, 4, 1, 2, 6, 14, 15, 16] * 2,
    "mixed": [0, 17, 3, 18, 2, 19, 13, 0, 8, 20, 9, 21, 5, 17, 12, 0] * 2,
    "large": [19, 20, 21, 17, 19, 18, 21, 20] * 4,
}


def digest(data):
    return sha256(data).hexdigest()


def corpus():
    ref, texts, _ = let_warm.baseline()
    cases = seq.cases()
    assert cases[13][0].encode() == texts["outside-if"]
    for name in let_warm.NAMES[1:]:
        cases.append((texts[name].decode(), ("--check",), "ok"))
    assert len(cases) == 22
    assert {i for trace in TRACES.values() for i in trace} == set(range(22))
    return ref, cases


def build(root):
    sp.run(["gcc", "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror",
            CLIENT, "-o", root / "meter"], check=True)


def field(data):
    return pack("=I", len(data)) + data


def record(case, answer):
    text, flags, _ = case
    status, out, err = answer
    return (field(text.encode()) + field((" ".join(flags) + "\n").encode())
            + pack("=I", status) + field(out) + field(err))


def packet(rows, indices):
    return pack("=I", len(indices)) + b"".join(rows[i] for i in indices)


def response_rows(answers):
    return [[status, out.decode(), err.decode()] for status, out, err in answers]


def install(root, key, ref, cases, stock, env):
    folder = root / key
    if key == "python":
        host.build(folder, None)
    else:
        let_host.build(folder, key)
    label = "python" if key == "python" else "new-" + key
    assert node_study.hashes(folder) == ref["builds"][label]
    (folder / CHILD.name).write_bytes(CHILD.read_bytes())
    answers = seq.fresh(folder, env, cases, stock)
    (folder / "sample.nova").unlink()
    for i, name in zip((13, *range(17, 22)), let_warm.NAMES, strict=True):
        assert response_rows(answers)[i] == ref["docs"][name]["answers"][label][1:]
    return answers


def measure(root, env, key, mode, payload, reject=False):
    folder = root / key
    result = sp.run([root / "meter", sys.executable, mode], input=payload, cwd=folder,
                    env=env, capture_output=True, timeout=90)
    if reject:
        assert result.returncode == -signal.SIGABRT and b"Assertion" in result.stderr, result
        (folder / "sample.nova").unlink()
        return
    assert result.returncode == 0 and not result.stderr, (key, mode, result.stderr[-500:])
    ns, first, peak, client = map(int, result.stdout.split())
    assert ns >= first > 0 and peak > client > 0
    return ns, first, peak, client


def smoke(root):
    ref, cases = corpus()
    env = dict(os.environ, PYTHONHASHSEED="0", LC_ALL="C")
    build(root)
    key = "python"
    # Smoke checks a plain copy of today's compiler against its sources.
    # A2 adds the stream validator and host to the exact file list of a
    # current installation. The timed study still pins its original files.
    required = ref["builds"][key].keys() | {"stream01.py", "stream01.h"}
    current = {name: digest((HERE.parent / name).read_bytes()) for name in required}
    smoke_ref = {**ref, "builds": {key: current}}
    answers = install(root, key, smoke_ref, cases, None, env)
    rows = [record(c, a) for c, a in zip(cases, answers, strict=True)]
    for mode in ("fresh", "pipe"):
        measure(root, env, key, mode, packet(rows, range(len(rows))))
    print("verified fresh pipe", len(rows))

    for i, part in ((3, 0), (0, 1), (3, 2)):
        broken = list(answers[i])
        if part:
            assert broken[part]
            broken[part] = bytes([broken[part][0] ^ 1]) + broken[part][1:]
        else:
            broken[part] = 0
        for mode in ("fresh", "pipe"):
            measure(root, env, key, mode, packet([record(cases[i], broken)], [0]), reject=True)
    print("rejected wrong-status wrong-out wrong-err")

    # The default capacity must be smaller than the actual body.
    r, w = os.pipe()
    try:
        capacity = fcntl.fcntl(r, fcntl.F_GETPIPE_SZ)
    finally:
        os.close(r)
        os.close(w)
    folder = root / key
    large = (cases[21][0], ("--emit-c",), "ok")
    (folder / "sample.nova").write_text(large[0])
    code, status, out, err = seq.cli.execute(folder, large[1], env)
    (folder / "sample.nova").unlink()
    assert code == "ok" and len(out) > capacity
    test = packet([record(large, (status, out, err)), rows[3], rows[0]], [0, 1, 2])
    for mode in ("fresh", "pipe"):
        measure(root, env, key, mode, test)
    print("verified large-reply")
