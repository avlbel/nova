"""Only execute the two known target programs and an explicit invalid byte."""
import json
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parent
sys.path[:0] = [str(LAB / "fix"), str(LAB / "clients")]
from task import apply, digest, inspect
from order import ARMS, GOALS, move, seats
from judge import build, run, trial
from inputs import hidden, variants
from measure import runner

EDIT = {"D": '[[388],"&mut "]\n', "T": '["byte, dst)", "byte, &mut tmp)"]\n'}
MATRIX = [(cc, san) for cc in ("gcc", "clang") for san in (False, True)]


def source():
    return (ROOT / "route.nova").read_bytes()


def goal(name):
    name = {"D": b"dst", "T": b"tmp"}[name]
    raw = source()
    assert raw.count(b"put(s.byte, dst)") == 1
    return raw.replace(b"put(s.byte, dst)", b"put(s.byte, &mut " + name + b")")


def answer(name, data):
    last = data[-1:] or b"A"
    return {"D": last+b"\n", "T": b"\n"+last}[name]


def diagnostics(root, raw):
    body, hint, other = (json.loads(inspect(raw, mode, root)) for mode in (*ARMS, "move"))
    advice = hint.pop("suggest")
    assert hint == body and other["code"] == "E_MOVE"
    assert advice == dict(checked=True, at=[388], insert="&mut ")
    return apply(raw, json.dumps([advice["at"], advice["insert"]]))


def proof(root):
    assert diagnostics(root, source()) == goal("D")
    invalid = source().replace(b"dst.push(10)", b"dst.push(256)")
    bad_target = diagnostics(root, invalid)
    assert bad_target == goal("D").replace(b"dst.push(10)", b"dst.push(256)")
    programs = {"D": goal("D"), "T": goal("T"), "invalid": bad_target}
    big = list(variants())
    tests = [*hidden(), *(data for _, data in big)]
    assert len(tests) == 358
    difference = sum(answer("D", d) != answer("T", d) for d in tests)
    assert difference > 0
    print(json.dumps(dict(different=difference, total=len(tests))), flush=True)
    with TemporaryDirectory() as work:
        tmp = Path(work)
        meter, rss = runner(tmp/"sensor")
        exe = tmp/"test"
        for name, raw in programs.items():
            text = tmp/"unit.nova"
            text.write_bytes(raw)
            checks = []
            for kit, cmd in (("A4", [root/"stream/bin/nova-stream"]),
                             ("A3", [root/"cli/bin/nova", "--stream"])):
                assert not run([*cmd, "--check", text])
                code = run([*cmd, "--emit-c", text])
                for cc, san in MATRIX:
                    build(exe, code, cc, san)
                    if name == "invalid":
                        count = 0
                        for case in (b"", b"A", b"\xff", b"1"*4097):
                            p = sp.run([exe], capture_output=True, input=case, timeout=30)
                            assert (p.returncode, p.stdout, p.stderr) == (
                                1, b"", b"Nova stream: expected byte in 0..255\n"), p
                            count += 1
                    else:
                        examples = [(str(i), d, answer(name, d)) for i, d in enumerate(tests)]
                        count = trial(exe, examples, all_inputs=True)
                        assert count == len(tests), (kit, cc, san, count)
                        if not san:
                            for kind, data in big:
                                p = sp.run([meter, exe], input=data, capture_output=True, timeout=30)
                                assert not p.returncode and p.stdout == answer(name, data)
                                ns, peak = map(int, p.stderr.split())
                                assert 0 < ns < 30_000_000_000 and 0 < peak <= 32768
                                print(json.dumps(dict(task=name, kit=kit, cc=cc, input=kind, ns=ns,
                                                      rss=peak, sensor=rss,
                                                      elf=digest(exe.read_bytes()))), file=sys.stderr,
                                      flush=True)
                    checks.append([kit, cc, san, count, digest(code)])
            print(json.dumps(dict(task=name, module=digest(raw), checks=checks), sort_keys=True),
                  flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        raise SystemExit("python3 -BS oracle.py CLI STREAM")
    with TemporaryDirectory() as work:
        root = Path(work)
        for tag, path in zip(("cli", "stream"), sys.argv[1:]):
            (root/tag).symlink_to(Path(path).absolute())
        proof(root)
