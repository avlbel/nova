"""Live protocol preflight, C baselines, hidden correctness checks and mutation controls."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

from inputs import TASKS, hidden, answer, variants
from send import seats, card, reply, PROMPT, command

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from verify import ENV, build, run


def controls():
    def reset(task, x):
        pieces = [answer(task, x[i:i+4096]) for i in range(0, len(x), 4096)]
        if task == "N":
            return b"%d\n" % sum(map(int, pieces))
        return b"".join(pieces)

    def wrong(task, x):
        if task == "N":
            return b"%d\n" % sum(a == b for a, b in zip(x[::2], x[1::2]))
        if task == "S":
            return b" ".join(x.split())
        return x.replace(b"\\n", b"\n").replace(b"\\t", b"\t").replace(b"\\\\", b"\\")

    for name in "SUN":
        counts = [sum(answer(name, x) != mutation(name, x) for x in hidden())
                  for mutation in (reset, wrong)]
        assert all(counts)
        print("mutations", name, *counts)


def data(task, large=False):
    for i, x in enumerate(hidden()):
        yield str(i), x, answer(task, x)
    if large:
        for name, x in variants():
            yield name, x, answer(task, x)


def trial(program, examples, *, all_inputs=False):
    count = 0
    for name, payload, expected in examples:
        if not all_inputs and len(payload) == 1 and payload[0] not in (
                0, 9, 10, 13, 32, 92, 110, 116, 128, 255):
            continue
        p = sp.run([program], input=payload, env=ENV, capture_output=True, timeout=20)
        if (p.returncode, p.stdout, p.stderr) != (0, expected, b""):
            return dict(case=name, status=p.returncode, expected=expected[:40].hex(),
                        actual=p.stdout[:40].hex(), stderr=p.stderr[:160].hex())
        count += 1
    return count


def baseline(tmp):
    for i, name in enumerate(TASKS, 1):
        examples = list(data(name, True))
        for words in (False, True):
            flags = [f"-DTASK={i}", "-DMANUAL"] + (["-DWORDS"] if words else [])
            for cc, san in (("gcc", False), ("gcc", True), ("clang", True)):
                exe = tmp / "control"
                build(exe, (ROOT / "host.c").read_bytes(), cc, san, [*flags, "-I", ROOT])
                result = trial(exe, examples, all_inputs=not san)
                assert isinstance(result, int), (name, cc, words, san, result)
                print(name, "wide" if words else "byte", cc, "san" if san else "opt", result, flush=True)


def complete(kit, dest):
    shutil.copytree(kit, dest / "kit")
    shutil.copyfile(ROOT / "card.nova", dest / "card.nova")
    shutil.copyfile(ROOT / "send.py", dest / "send.py")
    (dest / "logs").mkdir()


def protocol(tmp, kit):
    complete(kit, tmp)
    good = (tmp / "card.nova").read_text()
    assert len(seats()) == 18
    for seat, (name, rep, mode) in seats().items():
        instruction = PROMPT.replace("XX", seat)
        assert command(seat) in instruction
        reply_text = card(seat, tmp)
        assert command(seat, "...\n") in reply_text
        print(seat, name, rep, mode, sha256(reply_text.encode()).hexdigest())
    for i, (action, src) in enumerate((("read", ""), ("put", "fn a() {}\n"), ("put", good))):
        result = run([sys.executable, "-BS", tmp / "send.py", "01", action], input=src.encode())
        expected = card("01", tmp) if not i else reply("01", src, i, tmp)
        assert result.decode() == expected
        if i == 1:
            assert b"E_STREAM" in result
    assert result.decode().startswith("Принято.")
    rows = (tmp / "logs/01.jsonl").read_text().splitlines()
    assert len(rows) == 3 and json.loads(rows[-1])["source"] == good


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("python3 -BS judge.py PATH_TO_KIT")
    with tempfile.TemporaryDirectory() as work:
        controls()
        protocol(Path(work), Path(sys.argv[1]).absolute())
        baseline(Path(work))
