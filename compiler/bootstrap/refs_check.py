"""Replay the agent command, with the same oracle as the binary probes."""

from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
import tempfile

import flow_kit
import move_cases as cases
import move_check as move
import names_check
import verify as v

LIMIT = 131072


def program():
    return move.program() + (v.HERE / "report_ref.nova").read_text()


def expected(answer):
    if isinstance(answer, str):
        return 2, {"unknown": answer}
    if answer is None:
        return 2, {"unknown": "profile"}
    if answer[0] == "ok":
        result = {}
        if len(answer) == 3:
            result["function"] = answer[2]
        result["returns_ref_from"] = list(answer[1])
    else:
        code, pos, message, related = answer
        result = dict(code=code, message=message, pos=pos, related=list(related))
    return 0, {"prediction": result}


def wire(answer):
    status, obj = expected(answer)
    return status, json.dumps(obj, separators=(",", ":")).encode() + b"\n"


def verify(tool, raw, answer, *args):
    status, line = wire(answer)
    p = sp.run([tool, *args], input=raw, capture_output=True, timeout=15)
    # Exact bytes also reject repeated keys, extra lines and invalid UTF-8.
    assert (p.returncode, p.stdout, p.stderr) == (status, line, b""), (
        tool.name,
        raw[:200],
        p.returncode,
        p.stdout[:300],
        p.stderr[:300],
        line[:300],
    )
    return line


def special():
    yield b"", "profile"
    yield b"fn f(", "parse"
    yield b"fn f(){if let x=v[i]{}}", "bind"
    for src in (
        b"\x80",
        b"\xc0\x80",
        b"\xe0\x80\x80",
        b"\xed\xa0\x80",
        b"\xf4\x90\x80\x80",
        b"\xf0\x90",
    ):
        yield b"//" + src, "utf8"

    source = b"fn f(a:&bool)->&bool{return a}"
    ok = ("ok", ("a",))
    for n in (LIMIT - 1, LIMIT, LIMIT + 1):
        yield source.ljust(n), ok if n <= LIMIT else "size"
    yield b"//\0\x01\t\r\n" + source, ok
    yield b"fn f(a:&bool)->&bool{return a\0}", "parse"
    for size in (1, 3, 5, 17, 256, 1024):
        names = ["q" + str(i) for i in reversed(range(size))] + [
            "Z",
            "_",
            "aa",
            "a",
            "aB",
        ]
        params = ",".join(k + ":&bool" for k in names)
        body = "\n".join("if false{return " + k + "}" for k in names)
        source = f"fn f({params})->&bool{{\n{body}\nreturn a}}"
        yield source.encode(), ("ok", tuple(sorted(names)))
    for args, answer in move.bounds():
        if answer != move.flow.LIMIT:
            raw = args[0].encode()
            yield raw, answer if len(raw) <= LIMIT else "size"
    # More journal visits than the automatic budget of 16 per token.
    text = "fn f(a:&i32)->&i32{\n" + "if false{" * 1024
    text += "\n".join(f"let v{i}=Array<i32>()\nlet q{i}=v{i}" for i in range(64))
    text += "}" * 1024 + "\nreturn a}"
    yield text.encode(), "limit"


def replay(tools, rows):
    counts = Counter()
    digest = sha256()
    for raw, answer in rows:
        digest.update(len(raw).to_bytes(8, "little"))
        digest.update(raw)
        for tool in tools:
            verify(tool, raw, answer)
        digest.update(wire(answer)[1])
        counts[
            "unknown" if answer is None or isinstance(answer, str) else answer[0]
        ] += 1
    print(
        "commands",
        sum(counts.values()),
        dict(sorted(counts.items())),
        digest.hexdigest(),
        flush=True,
    )


def io_checks(tools):
    source = b"fn f(a:&bool)->&bool{return a}"
    for tool in tools:
        verify(tool, source, "arguments", "--invalid")
        with open("/dev/full", "wb") as target:
            for raw in (source, b""):
                p = sp.run([tool], input=raw, stdout=target, stderr=sp.PIPE, timeout=15)
                assert p.returncode == 1 and not p.stderr
    print("arguments and write errors ok", flush=True)


def capacity(root, code):
    (root / "lexer.c").write_bytes(code)
    src = b"fn f(z:&i32,a:&i32)->&i32{if true{return z}else{return a}}"
    answer = ("ok", ("a", "z"))
    size = len(wire(answer)[1])
    exe = root / "capacity"
    for room in (0, size - 1, size):
        sp.run(
            [
                "gcc",
                *v.FLAGS,
                f"-DREF_OUTPUT={room}",
                "-I",
                root,
                v.HERE / "refs_driver.c",
                "-o",
                exe,
            ],
            check=True,
        )
        verify(exe, src, answer if room == size else "output")
    print("output limits", 0, size - 1, size, flush=True)


def main():
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--tools", nargs=2, type=Path)
    mode.add_argument("--kits", nargs=2, type=Path)
    args = opt.parse_args()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        if args.smoke:
            tools = list(
                names_check.build(root, True, False, program, "refs_driver.c").values()
            )
            rows = cases.flow.frozen()
        else:
            if args.tools:
                tools = [p.resolve(strict=True) for p in args.tools]
            else:
                code = flow_kit.emit(args.kits, program().encode())
                print("C", len(code), sha256(code).hexdigest(), flush=True)
                capacity(root, code)
                tools = list(flow_kit.build(root, code, "refs_driver.c", True).values())
            rows = cases.expected()
        replay(tools, ((s.encode(), answer) for _, s, answer in rows))
        replay(tools, special())
        io_checks(tools)


if __name__ == "__main__":
    main()
