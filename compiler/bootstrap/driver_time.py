"""B4 library compiler startup, with exact-output checks outside the timer."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from statistics import median, quantiles
import subprocess as sp
import sys
import tempfile
from time import perf_counter_ns

import driver_check as dc
import host_time as ht
import verify as v

BASE = "3e6e4f99bde1d46342da8646d0407dc965d335f3"
ROUNDS = 32
CC = ("gcc", "clang")
MODES = ("base", "quiet", "copy", "json")
KEYS = [cc + "-" + key for cc in CC for key in MODES]
FIELDS = "order round case key ns rss_kib rc out_bytes err_bytes".split()


def inputs(rev):
    assert len(rev) == 40 and all(c in "0123456789abcdef" for c in rev)
    parts = (
        "lexer names fields headers literals expr program bind order "
        "signature projection locals scalar emit arithmetic"
    ).split()
    chunks = [
        sp.check_output(
            ["git", "-C", v.HERE, "show", f"{rev}:compiler/bootstrap/{part}.nova"]
        )
        for part in parts
    ]
    generator = b"".join(chunks)
    loan = (
        b"fn read(a:&mut Array<usize>)->usize{return a.len}\n"
        b"fn test(a:&mut Array<usize>){a.push(read(&mut a))}"
    )
    return {
        "small": (b"fn f(a:usize)->usize{return a+1}", "ok"),
        "parser": (b"".join(chunks[:9]), "ok"),
        "generator": (generator, "ok"),
        "early": (b"?" + generator, "E_SYNTAX"),
        "late": (generator + b"\nfn f(", "E_SYNTAX"),
        "range": (b"fn f(a:int[4..2]){}", "E_RANGE_TYPE"),
        "loan": (loan, "B4_BORROW"),
        "loan_end": (generator + b"\n" + loan, "B4_BORROW"),
        "cycle": (b"fn f(){f()}", "B4_CYCLE"),
        "profile": (b"fn keep(x:&i32)->&i32{return x}", "B4_PROFILE"),
        "check": (b"fn f()->usize{return x}", "B4_CHECK"),
        "empty": (b"", "B4_EMIT"),
        "utf8": (b"\xf0\x9f", "B4_INPUT"),
        "oversize": (b" " * 131073, "B4_INPUT"),
    }


def revision(directory):
    git = ["git", "-C", directory]
    sp.run([*git, "diff", "--exit-code", "HEAD", "--", "."], check=True)
    return sp.check_output([*git, "rev-parse", "HEAD"], text=True).strip()


def build(root, old):
    assert revision(old) == BASE
    sp.run(
        ["gcc", "-O2", "-std=c11", v.HERE / "driver_meter.c", "-o", root / "meter"],
        check=True,
    )
    for cc in CC:
        for index, src in enumerate((old, v.HERE)):
            exe = root / (cc + "-" + ("quiet" if index else "base"))
            start = perf_counter_ns()
            sp.run(
                [
                    sys.executable,
                    "-S",
                    "arithmetic_host.py",
                    exe,
                    "--cc",
                    cc,
                    "--places",
                ],
                cwd=src,
                check=True,
            )
            yield exe.name, (perf_counter_ns() - start), exe.stat().st_size


def sample(root, name, key):
    cc, mode = key.split("-")
    exe = root / (cc + "-" + ("base" if mode == "base" else "quiet"))
    args = [root / "meter", root / "sample", exe]
    if mode == "json":
        args.append(dc.FLAG)
    with (
        (root / name).open("rb") as src,
        (root / "out").open("wb") as out,
        (root / "err").open("wb") as err,
    ):
        p = sp.run(args, stdin=src, stdout=out, stderr=err, timeout=30)
    assert p.returncode in (0, 2), (name, key, p.returncode)
    ns, rss = map(int, (root / "sample").read_text().split())
    return (
        ns,
        rss,
        (p.returncode, (root / "out").read_bytes(), (root / "err").read_bytes()),
    )


def schedule(docs, rounds):
    for stage, *args in ht.schedule(docs, rounds, KEYS):
        if stage == "hot":
            yield args


def run(root, save, old, rounds):
    cpu = sorted(os.sched_getaffinity(0))
    assert len(cpu) == 1
    rev = revision(v.HERE)
    docs = inputs(rev)
    env = dict(
        platform=platform.platform(),
        cpu=cpu,
        python=sys.version.split()[0],
        cc=[sp.check_output([cc, "--version"], text=True).splitlines()[0] for cc in CC],
        base=BASE,
        revision=rev,
        seed=ht.SEED,
        rounds=rounds,
        build=list(build(root, old)),
        docs={},
    )
    expected = {}
    for name, (raw, code) in docs.items():
        (root / name).write_bytes(raw)
        rc, output, error = dc.invoke(root / "gcc-quiet", raw, dc.FLAG)
        assert bool(rc) == (code != "ok") == (not output) == bool(error)
        if error:
            info = dc.decode(raw, error)
            assert info["code"] == code, (name, info)
            if code != "B4_INPUT":
                dc.verify(raw.decode(), info)
        env["docs"][name] = dict(
            size=len(raw),
            source=sha256(raw).hexdigest(),
            code=code,
            c_bytes=len(output),
            c_hash=sha256(output).hexdigest(),
            error=error.decode(),
        )
        for key in KEYS:
            expected[name, key] = rc, output, error if key.endswith("-json") else b""
            assert sample(root, name, key)[2] == expected[name, key], (name, key)
    save.mkdir()
    (save / "host.json").write_text(json.dumps(env, indent=2) + "\n")
    with (save / "run.csv").open("x", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(FIELDS)
        for group in schedule(docs, rounds):
            name, key = group[-2:]
            ns, rss, result = sample(root, name, key)
            assert result == expected[name, key], (name, key)
            writer.writerow(
                [*group, ns, rss, result[0], len(result[1]), len(result[2])]
            )


def verify(save, rounds):
    env = json.loads((save / "host.json").read_text())
    assert len(env["cpu"]) == 1 and env["rounds"] == rounds and env["seed"] == ht.SEED
    assert env["base"] == BASE
    docs = inputs(env["revision"])
    assert list(docs) == list(env["docs"])
    for name, (raw, code) in docs.items():
        meta = env["docs"][name]
        assert meta["size"] == len(raw) and meta["source"] == sha256(raw).hexdigest()
        assert meta["code"] == code and (meta["c_bytes"] > 0) == (code == "ok")
        error = meta["error"].encode()
        if code != "ok":
            assert dc.decode(raw, error)["code"] == code
            assert meta["c_hash"] == sha256(b"").hexdigest()
        else:
            assert not error
    points = {}
    with (save / "run.csv").open() as src:
        reader = csv.reader(src)
        assert next(reader) == FIELDS
        for group, row in zip(schedule(docs, rounds), reader, strict=True):
            assert list(map(str, group)) == row[:4]
            ns, rss, rc, body, error = map(int, row[4:])
            meta = env["docs"][group[2]]
            assert ns > 0 and rss > 0 and rc == 2 * (meta["code"] != "ok")
            assert body == meta["c_bytes"]
            assert error == len(meta["error"].encode()) * group[-1].endswith("-json")
            points[tuple(group)] = ns, rss
    print("order case cc ratio ms KiB q1 median q3 wins rss_ratio")
    for order in ("ab", "ba"):
        for name in docs:
            for cc in CC:

                def series(mode):
                    return [
                        points[order, r, name, cc + "-" + mode] for r in range(rounds)
                    ]

                for a, b in (("quiet", "base"), ("json", "quiet"), ("copy", "quiet")):
                    now = series(a)
                    times, memory = zip(
                        *((x / u, y / v) for (x, y), (u, v) in zip(now, series(b)))
                    )
                    q = (
                        quantiles(times, n=4, method="inclusive")
                        if rounds > 1
                        else times * 3
                    )
                    print(
                        order,
                        name,
                        cc,
                        a + "/" + b,
                        round(median(x for x, _ in now) / 1e6, 6),
                        median(y for _, y in now),
                        *(round(x, 5) for x in q),
                        sum(t < 1 for t in times),
                        round(median(memory), 5),
                    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    group = opt.add_mutually_exclusive_group(required=True)
    group.add_argument("--new", type=Path)
    group.add_argument("--match", type=Path)
    opt.add_argument("--baseline", type=Path, help="compiler/bootstrap from " + BASE)
    opt.add_argument("--small", action="store_true")
    args = opt.parse_args()
    rounds = 1 if args.small else ROUNDS
    if args.new:
        if not args.baseline:
            opt.error("--new requires --baseline")
        with tempfile.TemporaryDirectory() as work:
            run(Path(work), args.new, args.baseline.resolve(), rounds)
    verify(args.match or args.new, rounds)
