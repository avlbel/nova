"""A12. Compare both C programs for each source and establish schedule hashes."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from generate import HERE, COMPILER, MODES, generate
ALPHA = COMPILER / "alpha"
LAB = ALPHA / "clients"
sys.path[:0] = [str(LAB), str(ALPHA)]
from measure import clients, digest, text_size
from judge import build, run, data, trial
from inputs import TASKS

MATRIX = (("gcc", False, 4096, 358), ("clang", False, 4096, 112),
          ("gcc", True, 4096, 112), ("clang", True, 4096, 112),
          ("gcc", False, 17, 85), ("gcc", False, 1, 85))


def sources():
    files = clients()
    files["W", "wc"] = ALPHA / "wc.nova"
    files["R", "crlf"] = ALPHA / "crlf.nova"
    assert len(files) == 18 and len(set(p.read_bytes() for p in files.values())) == 18
    return files


def bss(path):
    sizes = [int(s.split()[1]) for s in run(["size", "-A", path]).decode().splitlines()
             if s.startswith(".bss")]
    assert sum(sizes) > 0
    return sum(sizes)


def programs(nova, path):
    src = path.read_text()
    original = run([nova, "--stream", "--emit-c", path])
    for mode in MODES:
        decision, code = generate(src, mode)
        assert decision == mode, (path, mode, decision)
        assert (original == code) == (mode == "plain")
        assert (b"NStreamInput" in code) == (mode == "bytes")
        assert (b"input[i] = bytes[i]" in code) == (mode == "plain")
        assert run([sys.executable, "-BS", HERE / "generate.py", mode, path]) == code
        yield mode, code


def check_task(nova, task, files):
    inputs = list(data(task, True))
    small = [e for e in inputs if len(e[1]) <= 8193]
    assert len(inputs) == 358
    for (name, tag), path in files.items():
        if name != task:
            continue
        sizes = []
        for mode, code in programs(nova, path):
            with TemporaryDirectory() as work:
                counts = []
                for cc, san, block, n in MATRIX:
                    exe = Path(work) / "trial"
                    flags = [] if block == 4096 else [f"-DNOVA_STREAM_BLOCK={block}"]
                    build(exe, code, cc, san, flags)
                    count = trial(exe, inputs if block == 4096 else small, all_inputs=n == 358)
                    assert count == n, (path, mode, cc, san, block, count)
                    counts.append([cc, san, block, count])
                    if n == 358:
                        raw = exe.read_bytes()
                        elf = digest(raw)
                        text = text_size(exe)
                        sizes.append(bss(exe))
                yield dict(task=task, variant=tag + "-" + mode, source=digest(path.read_bytes()),
                           sha256=elf, c11=digest(code), size=len(raw), text=text,
                           bss=sizes[-1], runs=counts)
        assert sizes[0] - sizes[1] == 32768, (name, tag, sizes)


def hashes():
    entries = [json.loads(row) for row in (HERE / "tested.jsonl").read_text().splitlines()]
    result = {}
    files = sources()
    for entry in entries:
        key = entry["task"], entry["variant"]
        client, mode = key[1].split("-")
        path = files[key[0], client]
        assert entry["source"] == digest(path.read_bytes())
        action, unit = generate(path.read_text(), mode)
        assert action == mode and digest(unit) == entry["c11"]
        assert entry["runs"] == list(map(list, MATRIX))
        assert key not in result and 0 < entry["text"] < entry["size"]
        result[key] = entry["sha256"]
    assert set(result) == {(task, tag+"-"+mode) for task, tag in files for mode in MODES}
    return result


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3):
        raise SystemExit("python3 -BS preflight.py NOVA [TASKS]")
    paths = sources()
    for group in sys.argv[2] if len(sys.argv) == 3 else TASKS:
        assert group in TASKS
        for record in check_task(Path(sys.argv[1]).absolute(), group, paths):
            print(json.dumps(record, sort_keys=True), flush=True)
