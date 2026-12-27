"""Проверка правок через автономный owner --with-series и GCC."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess as sp
import tempfile

from cases import ENTRIES, ROOT, source

LIMIT = 2048
INSTALL = ROOT.parents[1] / "bootstrap/diagnostic-results/series-install.txt"
DRIVER = ("\nint main(void) {\n" + "".join(
    f'    for (size_t x = 0; x < {LIMIT}; ++x)\n'
    f'        if (printf("%zu\\n", fn_{name}(x)) < 0) return 1;\n'
    for name in ENTRIES) + "    return fflush(stdout) != 0;\n}\n").encode()
OK = [0, ""]


def fixtures(inputs):
    for label, module, expected in inputs:
        assert set(expected) == set(ENTRIES), label
        assert all(len(expected[k]) == LIMIT for k in ENTRIES), label
        answers = "".join(f"{v}\n" for k in ENTRIES for v in expected[k]).encode()
        yield label, source(module).encode(), answers


def status(process):
    return [process.returncode, process.stderr.decode()]


def decision(label, line):
    if line == "0\n":
        return OK
    assert line.startswith("{") and line.endswith("\n"), (label, line)
    error = json.loads(line)
    assert list(error) == ["code", "reason", "pos", "span"], (label, error)
    assert json.dumps(error, separators=(",", ":")) + "\n" == line, label
    assert error["code"] in {"B4_PROFILE", "B4_BORROW", "B4_CHECK", "B4_CYCLE",
                              "B4_LIMIT", "E_SYNTAX", "E_RANGE_TYPE"}, (label, error)
    return [2, line]


def compare(label, actual, expected):
    if actual == expected:
        return
    for i, (got, want) in enumerate(zip(actual.splitlines(True), expected.splitlines(True))):
        if got != want:
            k, x = divmod(i, LIMIT)
            raise AssertionError((label, ENTRIES[k], x, got, want))
    raise AssertionError((label, "output length", len(actual), len(expected)))


def execute(kit, work, item, line):
    label, raw, expected = item
    wanted = decision(label, line)
    one = sp.run([kit / "check"], input=raw, capture_output=True, timeout=30)
    assert status(one) == wanted and not one.stdout, (label, "check", status(one), wanted)
    emit = sp.run(["bash", kit / "c11.sh", "--diagnostics=json"], input=raw,
                  capture_output=True, timeout=30)
    assert status(emit) == wanted and bool(emit.stdout) == (wanted == OK), (
        label, "c11.sh", status(emit), wanted)
    row = dict(label=label, source=sha256(raw).hexdigest(), check=status(one), c11=status(emit))
    if wanted != OK:
        return row
    exe = work / "probe"
    cc = sp.run(["gcc", "-std=c11", "-pedantic-errors", "-x", "c", "-", "-o", exe],
                input=emit.stdout + DRIVER, capture_output=True, timeout=30)
    assert status(cc) == OK and not cc.stdout, (label, "gcc", status(cc), cc.stdout)
    run = sp.run([exe], capture_output=True, timeout=30)
    assert status(run) == OK, (label, "probe", status(run))
    compare(label, run.stdout, expected)
    exe.unlink()
    return dict(row, gcc=status(cc), probe=status(run), answers=sha256(run.stdout).hexdigest())


def groups(items):
    for start in range(0, len(items), 16):
        yield items[start:start + 16]


def verify_owner(digest):
    refs = INSTALL.read_text().splitlines()
    assert digest in {r.split()[-1] for r in refs if r.startswith("owner-")}, digest


def record(kit, items):
    digest = sha256((kit / "SHA256SUMS").read_bytes()).hexdigest()
    verify_owner(digest)
    sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"],
           cwd=kit, check=True, timeout=30)
    version = sp.check_output(["gcc", "-dumpfullversion"], timeout=10).decode().strip()
    yield dict(SHA256SUMS=digest, gcc=version)
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        for batch in groups(items):
            paths = [work / f"{i}.nova" for i in range(len(batch))]
            for path, (_, raw, _) in zip(paths, batch):
                path.write_bytes(raw)
            p = sp.run([kit / "check-series", *paths], capture_output=True, timeout=30)
            assert status(p) == OK, (batch[0][0], "check-series", status(p), p.stdout)
            yield {"check-series": status(p), "stdout": p.stdout.decode()}
            for item, line in zip(batch, p.stdout.decode().splitlines(True), strict=True):
                yield execute(kit, work, item, line)


def verify(rows, items):
    log = iter(rows)
    header = next(log)
    verify_owner(header["SHA256SUMS"])
    assert header["gcc"], header
    refused = Counter()
    for batch in groups(items):
        packet = next(log)
        assert packet["check-series"] == OK, (batch[0][0], packet)
        lines = packet["stdout"].splitlines(True)
        assert len(lines) == len(batch), (batch[0][0], "check-series", len(lines), len(batch))
        for (label, raw, answers), line in zip(batch, lines, strict=True):
            wanted = decision(label, line)
            row = dict(label=label, source=sha256(raw).hexdigest(), check=wanted, c11=wanted)
            if wanted == OK:
                row.update(gcc=OK, probe=OK, answers=sha256(answers).hexdigest())
            else:
                refused[json.loads(line)["code"]] += 1
            actual = next(log)
            assert actual == row, (label, actual, row)
    assert items and not list(log)
    passed = len(items) - refused.total()
    print(f"B4 owner, GCC {header['gcc']}, модулей {len(items)}, допущено {passed}, "
          f"ответов {passed * len(ENTRIES) * LIMIT}, отказов {refused.total()} {dict(refused)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if not __debug__ or bool(args.kit) != bool(args.new):
        parser.error("Запустите без -O, укажите --kit и --new вместе или опустите оба ключа")
    if args.new and (args.new.exists() or args.new.is_symlink()):
        parser.error("--new требует нового каталога")
    from edit_grade import b4_inputs
    items = list(fixtures(b4_inputs()))
    folder = args.new or ROOT / "b4"
    archive = folder / "results.jsonl"
    if args.new:
        rows = list(record(args.kit, items))
        verify(rows, items)
        folder.mkdir()
        with archive.open("x") as f:
            for row in rows:
                print(json.dumps(row), file=f)
    else:
        verify([json.loads(s) for s in archive.read_text().splitlines()], items)


if __name__ == "__main__":
    main()
