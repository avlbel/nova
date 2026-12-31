"""Exercise decimal and its protocol before collecting any live solutions."""
import json
from pathlib import Path
import resource
import shutil
import signal
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

from play import ROOT, LAB, PROMPT, card, digest, reply, seats, unit
from rewrite import LIB, shorten, solutions
from judge import ENV, build, data, run, trial

HIGH = 2 ** 64 - 1
WC = (ROOT.parent / "wc.nova").read_bytes()
OPTIONS = (("gcc", False), ("clang", False), ("gcc", True), ("clang", True))


def install(directory, kit):
    directory.mkdir()
    (directory / "logs").mkdir()
    for file in (ROOT / "play.py", ROOT / "decimal.nova", LAB / "send.py", LAB / "card.nova"):
        shutil.copyfile(file, directory / file.name)
    shutil.copytree(kit, directory / "kit")


def client_test(tmp, kit):
    assert WC.count(LIB + b"\n") == 1
    src = shorten(WC)
    assert unit(src, True) == src + b"\n" + LIB
    prefix = src + b"//" + b"x" * (131072 - len(unit(src, True)) - 2)
    assert len(unit(prefix, True)) == 131072
    for name, text, use, expect in [
            ("missing", src, False, "B4_PROFILE"), ("duplicate", WC, True, "E_SYNTAX"),
            ("limit", prefix, True, None), ("over", prefix + b"x", True, "B4_INPUT")]:
        result = reply(kit, text, use, 1)
        if expect is None:
            assert result.startswith("Принято.")
            run([kit / "bin/nova-stream", "--emit-c", "-"], input=unit(text, use))
        else:
            assert json.loads(result.splitlines()[0])["code"] == expect
        print(name, result.splitlines()[0])
    path = tmp / "terminal"
    install(path, kit)
    for seat in ("01", "04"):
        cli = [sys.executable, "-BS", path / "play.py", seat]
        assert run([*cli, "read"]).decode() == card(seat)
        flag = ["--decimal"] if seat == "04" else []
        for n, body in enumerate([src, WC] if not flag else [WC, src], 1):
            resp = run([*cli, "put", *flag], input=body).decode()
            assert resp == reply(kit, body, bool(flag), n)
            assert resp.startswith("Принято.") == (n == 2)


def boundaries(tmp, tool, tag):
    text = unit(shorten(WC), True)
    source = tmp / "module.nova"
    source.write_bytes(text)
    lib = run([*tool, "--emit-c", source])
    code = b"#define main stream_main\n" + lib + b"\n" + (ROOT / "digits.h").read_bytes()
    line = text[:text.index(b"        out.push(48")].count(b"\n") + 1
    err = f"{line}:9: Nova trap: stack capacity\n".encode()
    numbers = sorted({0, 1, HIGH-1, HIGH, *[10**p + n for p in range(1, 20) for n in (-1, 0, 1)]})
    exe = tmp / "digits"
    for cc, san in OPTIONS:
        build(exe, code, cc, san)
        for value in numbers:
            digits = str(value).encode()
            answer = b"*" + digits * 2
            for cap in (len(answer), len(answer)-1, len(digits)):
                p = sp.run([exe, str(value), str(cap)], capture_output=True, env=ENV, timeout=20)
                expected = ((0, answer, b"") if cap == len(answer)
                            else (-signal.SIGABRT, b"", err))
                assert (p.returncode, p.stdout, p.stderr) == expected, (value, cap, p, expected)
        print("digits", tag, cc, san, len(numbers), line, digest(lib), flush=True)


def check_six(tmp, kit, cli):
    samples = list(data("N", True))
    module = tmp / "module.nova"
    exe = tmp / "program"
    for row, _, small in solutions():
        raw = unit(small, True)
        module.write_bytes(raw)
        for name, tool in (("A3", [cli, "--stream"]), ("A4", [kit / "bin/nova-stream"])):
            assert not run([*tool, "--check", module])
            c = run([*tool, "--emit-c", module])
            build(exe, c, "gcc", False)
            assert trial(exe, samples, all_inputs=True) == 358
            print("rewrite", row["seat"], name, digest(raw), digest(c), digest(exe.read_bytes()))
    # Deliberately omit the LF and the counting operation in independent controls.
    for task, src, before, after in (
            ("N", raw, b"    out.push(10)", b"    out.push(32)"),
            ("W", WC, b"s.words + 1", b"s.words + 0")):
        assert src.count(before) == 1
        module.write_bytes(src.replace(before, after))
        c = run([kit / "bin/nova-stream", "--emit-c", module])
        build(exe, c, "gcc", False)
        result = trial(exe, list(data(task)), all_inputs=True)
        assert isinstance(result, dict)
        print("mutation", task, result["case"])


def main(cli, kit):
    for seat, (name, rep, mode) in seats().items():
        print(seat, name, rep, mode, digest(PROMPT.replace("XX", seat).encode()),
              digest(card(seat).encode()))
    print("library", len(LIB), digest(LIB))
    with TemporaryDirectory() as work:
        tmp = Path(work)
        client_test(tmp, kit)
        boundaries(tmp, [cli, "--stream"], "A3")
        boundaries(tmp, [kit / "bin/nova-stream"], "A4")
        check_six(tmp, kit, cli)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("python3 -BS prepare.py NOVA STREAM_KIT")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    main(*(Path(s).absolute() for s in sys.argv[1:]))
