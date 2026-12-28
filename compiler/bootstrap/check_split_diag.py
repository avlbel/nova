"""Audit A/B check and both series encodings, including ASan, UBSan and leaks."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import os
from pathlib import Path
import resource
import signal
import subprocess as sp
from tempfile import TemporaryDirectory, TemporaryFile

import driver_check as dc
import fixed_diagnostics
import headroom
from historical_borrow import ORACLE, run
import native_series_check
import nested_borrow
import nested_errors
from series_replay import TAGS, batch, encoded
from series_reply import negatives
from verify import SAN


def prepare(root, check):
    fixed_diagnostics.prepare(root)
    fixed = [((root / f"{i}.nova").read_bytes(), (root / f"{i}.json").read_bytes())
             for i in range(242)]
    ordered = [nested_borrow.expected(marked)
               for _, marked in (*nested_borrow.matrix(), *nested_borrow.extras())]
    mixed = []
    for _, row, category, reason in nested_errors.cases():
        raw, _, allowed = nested_errors.expected(row, category, reason)
        # Three mixed cases permit two positions. Pin A's exact choice below.
        error = run([check], raw)[2] if len(allowed) > 1 else next(iter(allowed))
        assert error in allowed
        mixed.append((raw, error))

    errors = {}

    def record(group, cases, count, admitted, overlaps, digest):
        assert len(cases) == count
        assert sum(not err for _, err in cases) == admitted
        assert sum(b'"B4_BORROW"' in err for _, err in cases) == overlaps
        h = sha256()
        for i, (raw, err) in enumerate(cases):
            h.update(sha256(raw).digest() + sha256(err).digest())
            name = f"{group}-{i}"
            (root / name).write_bytes(raw)
            errors[name] = err
        assert h.hexdigest() == digest, (group, h.hexdigest())
        print(group, count, "admitted", admitted, "overlap", overlaps, digest, flush=True)

    record("fixed", fixed, 242, 85, 129, ORACLE)
    record("ordered", ordered, 764, 309, 455,
           "19afc8452d027c15c0141406abdac845b47a4dea287a5d3f27a9fddb2131f964")
    record("mixed", mixed, 31, 0, 25,
           "ba83856427b29545dfb91055f6999dee65f7c8b33da09b79deb41ed2df7cfab6")
    return errors


def programs(source, out, cc):
    out.mkdir()
    flags = ["-std=c11", "-pedantic-errors"]
    local = ["-DB4_LOCAL_SCRATCH"]
    full = out / "full"
    sp.run([cc, *flags, "-O2", *local, "series_check.c", "-o", full],
           cwd=source, check=True, timeout=120)
    flags += ["-O1", *SAN]
    if cc == "clang" and os.getenv("CLANG_SAN_RESOURCE"):
        flags += ["-resource-dir", os.environ["CLANG_SAN_RESOURCE"]]

    def instrument(name, driver, *options):
        exe, obj = out / name, out / (name + ".o")
        sp.run([cc, *flags, *options, "-c", driver, "-o", obj],
               cwd=source, check=True, timeout=180)
        # Clang links a static runtime. Check references from the host itself.
        refs = sp.check_output(["nm", "-u", obj])
        assert b"__asan_report_" in refs and b"__ubsan_handle_" in refs, exe
        sp.run([cc, *flags, "-no-pie", obj, "-o", exe], check=True, timeout=120)
        return exe

    return ([source / "check", instrument("single-san", "native_check_driver.c")],
            [source / "check-series", instrument("brief-san", "series_check.c", *local, "-DB4_BRIEF")],
            [full, instrument("full-san", "series_check.c", *local)])


def failures(folder, singles, brief, full):
    for app in singles:
        assert run([app, "--"]) == (
            2, b"", b'{"code":"B4_INPUT","reason":"arguments","pos":null,"span":null}\n')
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            p = sp.run([app], stdin=fd, capture_output=True, timeout=30)
            assert (p.returncode, p.stdout, p.stderr) == (1, b"", b""), app
        finally:
            os.close(fd)
        with open("/dev/full", "wb") as stream:
            p = sp.run([app], input=b"?", stdout=sp.PIPE, stderr=stream, timeout=30)
            assert (p.returncode, p.stdout) == (1, b""), app

    # Permit the first record only. A prefix left by a write failure cannot
    # serve as a batch result, even if its first record looks valid.
    for apps, first in ((brief, b"0\n"), (full, encoded(0, b""))):
        def limit():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (len(first), len(first)))

        for app in apps:
            with TemporaryFile() as output:
                p = sp.run([app, "valid", "early"], cwd=folder, stdout=output,
                           stderr=sp.PIPE, preexec_fn=limit, timeout=30)
                output.seek(0)
                assert (p.returncode, output.read(), p.stderr) == (1, first, b""), app


def audit(tag, root, builds, kits, errors):
    work, kit = root / tag, kits / tag
    work.mkdir()
    variants = [programs(builds / tag / side, work / side, tag.split("-")[1])
                for side in ("a", "b")]
    singles, brief, full = [a + b for a, b in zip(*variants, strict=True)]
    print(tag, "nm -u ASan+UBSan", 6, os.environ["ASAN_OPTIONS"], flush=True)
    for name, apps in (("brief", brief), ("full", full)):
        directory = work / name
        directory.mkdir()
        (directory / "owner-gcc").symlink_to(builds / "owner-gcc/a")
        native_series_check.verify(directory, kits, apps, brief=name == "brief")

    folder = work / "brief/inputs"
    failures(folder, singles, brief, full)
    names = sorted(p.name for p in folder.iterdir())
    assert len(names) == 16
    good = b"fn f()->usize{return 42}"
    extra = {
        "-": good.ljust(131071), "crlf": b"fn f(){\r\nreturn a\r\n}",
        "two": b"fn f(){missing()}\nfn g(", "dense-error": b"?" * 131072,
        "zero": good, "dense": headroom.repeated("1", 11),
    }
    for name, raw in extra.items():
        (folder / name).write_bytes(raw)
    for name in errors:
        (folder / name).symlink_to(root / "oracle" / name)

    replies = {".": encoded(1, b"")}
    for name in [*errors, *names, *extra]:
        raw = (folder / name).read_bytes()
        status, out, err = run([singles[0]], raw)
        assert not out and status in (0, 2), (tag, name, status, err)
        if name in errors:
            assert err == errors[name], (tag, name, err, errors[name])
        for app in singles[1:]:
            assert run([app], raw) == (status, b"", err), (tag, app, name)
        replies[name] = encoded(status, err)
        args = ["0"] if name == "zero" else []
        code, body, diagnostic = dc.invoke(kit / "emit", raw, dc.FLAG, *args)
        if name in ("zero", "dense"):
            assert status == 0 and (code, body, diagnostic) == (
                2, b"", b'{"code":"B4_EMIT","reason":"generation","pos":null,"span":null}\n')
        else:
            assert (code, diagnostic) == (status, err) and bool(body) == (status == 0), (tag, name)
    assert replies["-"] == replies["max"] == encoded(0, b"")
    assert b'"pos":"2:8","span":[16,17]' in replies["crlf"]
    assert b'"pos":"EOF","span":[23,23]' in replies["two"]

    paths = [*errors, *extra]
    groups = [paths[i:i+16] for i in range(0, len(paths), 16)]
    groups += [["max", "early", ".", "valid"] * 4, ["dense-error", "valid"] * 8]
    for group in groups:
        expected = [replies[name] for name in group]
        rc = int("." in group)
        assert batch(brief, folder, group, rc, brief=True) == expected
        assert batch(full, folder, group, rc) == expected
    print(tag, "verified A+B ordinary and sanitized, inputs", len(replies) - 1,
          "extra batches", len(groups), "generation only", 2, "IO ok", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("builds", type=Path)
    opt.add_argument("kits", type=Path)
    args = opt.parse_args()
    builds, kits = args.builds.resolve(strict=True), args.kits.resolve(strict=True)
    os.environ["ASAN_OPTIONS"] = "detect_leaks=1:halt_on_error=1"
    os.environ["UBSAN_OPTIONS"] = "halt_on_error=1"
    print("invalid replies rejected", negatives(), flush=True)
    with TemporaryDirectory() as work:
        root = Path(work)
        errors = prepare(root / "oracle", kits / TAGS[0] / "check")
        with ProcessPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(audit, tag, root, builds, kits, errors) for tag in TAGS]
            for job in jobs:
                job.result()
