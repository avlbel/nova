"""Cross-check trusted weave libraries with an installed B4 owner kit."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess as sp
import tempfile

if __package__:
    from . import bridge
else:
    import bridge
from impact.batch.review import Cost, driver, encoded, observe, parse
from impact.returns.effects import Trap

HERE = bridge.HERE
ARCHIVE = HERE / "owner.jsonl"
INSTALL = HERE.parents[1] / "bootstrap/diagnostic-results/series-install.txt"


def jobs(m, audit=True):
    return parse(dict(target="rule", **bridge.request(m, audit=audit)))


def fixtures():
    for table in bridge.tables():
        m = table["module"]
        for form in bridge.case.FORMS:
            for label, detail in table["examples"].items():
                yield m, form, label, bridge.pair(m, form, detail["source"]), detail
            for label, pair in bridge.controls(m, form):
                yield m, form, label, pair, None


def digest(raw):
    return sha256(raw).hexdigest()


def fingerprint(values):
    data = {k: list(map(encoded, xs)) for k, xs in values.items()}
    return digest(json.dumps(data, sort_keys=True, separators=(",", ":")).encode())


def same(label, expected, actual):
    assert expected.keys() == actual.keys(), (label, "outputs")
    for name, old in expected.items():
        new = actual[name]
        assert len(old) == len(new), (label, name, len(old), len(new))
        if old != new:
            i = next(i for i, x in enumerate(old) if x != new[i])
            raise AssertionError((label, name, i, old[i], new[i]))


def verify_owner(stamp):
    assert stamp in {line.split()[-1] for line in INSTALL.read_text().splitlines()
                     if line.startswith("owner-")}, stamp


def series(kit, work, raw):
    paths = [work / f"side{i}.nova" for i in range(len(raw))]
    for path, data in zip(paths, raw, strict=True):
        path.write_bytes(data)
    result = sp.run([kit / "check-series", *paths], capture_output=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (0, b"0\n"*len(paths), b""), result


def observe_owner(kit, work, label, raw, checks, flags):
    for cmd in ([kit / "check"], ["bash", kit / "c11.sh", "--diagnostics=json"]):
        result = sp.run(cmd, input=raw, capture_output=True, timeout=30)
        assert not result.returncode and not result.stderr, (label, cmd[0], result.stderr)
        assert bool(result.stdout) == (len(cmd) > 1), label
    source = result.stdout
    main = driver([j.entry for j in checks]).encode()
    exe = work / "clients"
    sp.run(["gcc", "-std=c11", "-O2", *flags, "-x", "c", "-", "-o", exe],
           input=source + main, check=True, timeout=30)
    cost = Cost()
    values = {j.entry: observe(exe, i, j.domain, cost) for i, j in enumerate(checks)}
    return values, digest(source), cost.launches


def metadata(m, form, name, i, data):
    return dict(module=m, form=form, case=name, side=i, source=digest(data))


def record(kit):
    stamp = digest((kit / "SHA256SUMS").read_bytes())
    verify_owner(stamp)
    sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"],
           check=True, cwd=kit, timeout=30)
    flags = (["-fsanitize=address,undefined", "-fno-sanitize-recover=all", "-no-pie"]
             if os.getenv("LANE_SANITIZE") else [])
    version = sp.check_output(["gcc", "-dumpfullversion"], text=True).strip()
    yield dict(owner=stamp, gcc=version, sanitize=bool(flags),
               cases=digest((HERE / "cases.json").read_bytes()))
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for m, form, name, raw, detail in fixtures():
            series(kit, work, raw)
            _, _, audited = bridge.run(raw, m, audit=True, execute=True)
            checks = jobs(m)
            pair = {}
            rows = []
            for side, data in enumerate(raw):
                row = metadata(m, form, name, side, data)
                python = {k: v[side] for k, v in audited.items()}
                actual, c11, launches = observe_owner(kit, work, row, data, checks, flags)
                same(row, python, actual)
                for key, xs in actual.items():
                    pair.setdefault(key, []).append(xs)
                traps = sum(isinstance(x, Trap) for xs in actual.values() for x in xs)
                rows.append(dict(row, c11=c11, python=fingerprint(python), b4=fingerprint(actual),
                                 launches=launches, traps=traps))
            if detail is None:
                bridge.check_control(m, name, pair)
            else:
                bridge.compare(m, detail, pair)
            yield from rows


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def verify(rows):
    assert len(rows) == 97
    header = rows[0]
    verify_owner(header["owner"])
    assert header["cases"] == digest((HERE / "cases.json").read_bytes())
    assert header["gcc"] and type(header["sanitize"]) is bool
    n = launches = traps = 0
    by_source = {}
    for m, form, name, raw, detail in fixtures():
        checks = jobs(m)
        for side, data in enumerate(raw):
            row = rows[1 + n]
            for k, value in metadata(m, form, name, side, data).items():
                assert row[k] == value, (n, k)
            assert all(re.fullmatch("[0-9a-f]{64}", row[k]) for k in ("b4", "c11"))
            assert row["b4"] == row["python"]
            stamp = row["b4"], row["c11"]
            assert by_source.setdefault(row["source"], stamp) == stamp
            # risk(0) requires a restart. In the new trap control, every other
            # consumer stops on the final point, so no additional launch.
            assert row["launches"] == len(checks) + 1
            assert row["traps"] == (len(checks) if side and name == "trap" else 1)
            launches += row["launches"]
            traps += row["traps"]
            n += 1
    assert n == 96
    return dict(versions=n, unique=len(by_source), observations=n*114752,
                launches=launches, traps=traps, **header)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--new", type=Path)
    args = parser.parse_args()
    if not __debug__ or bool(args.kit) != bool(args.new):
        parser.error("keep assertions, use --kit and --new together")
    if args.new:
        if args.new.exists() or args.new.is_symlink():
            parser.error("need a fresh file")
        rows = list(record(args.kit.resolve()))
        verify(rows)
        with args.new.open("x") as f:
            for row in rows:
                print(json.dumps(row, separators=(",", ":")), file=f)
    print(json.dumps(verify(read(args.new or ARCHIVE))))


if __name__ == "__main__":
    main()
