"""Place both implementations at fixed addresses and measure both assignments."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
from itertools import product
import json
from math import sqrt
import os
from pathlib import Path
import platform
import re
from statistics import median, quantiles
import subprocess as sp
import sys
import tempfile

import add_check
import arithmetic_host
import emit_check
import verify as v

NATIVE = v.HERE.parent / "trials" / "replacements" / "native"
sys.path.insert(0, str(NATIVE))
import series  # noqa: E402

m = series.m
SEEDS = (231307, 231317)
SLOTS = ("AA", "AB", "BA", "BB")
BUILD = "cc task contrast offset roles source left_obj right_obj left_addr right_addr left_size right_size left_code right_code sha".split()
RAW = "cc task contrast offset roles pair reverse left_ns right_ns checksum peak_kib".split()
FLAGS = ["-O3", "-std=c11", "-fPIC"]


def sha(data):
    return sha256(data).hexdigest()


def command(*args, stdin=None):
    return sp.check_output(args, input=stdin, timeout=90)


def symbol(path, name):
    matches = [
        s.split()
        for s in command("nm", "-S", path).decode().splitlines()
        if s.endswith(" T " + name)
    ]
    (line,) = matches
    return tuple(int(k, 16) for k in line[:2])


def slot(i, shift):
    return 0x700000 + 1024 * i + shift


def sections(root, cc, source, kind):
    obj = root / (kind + ".o")
    command(cc, *FLAGS, "-c", "-x", "c", "-", "-o", obj, stdin=source.encode())
    at, size = symbol(obj, "fn_apply")
    assert at + size < 768
    entries = []
    for i, name in enumerate(("ref", "fn_apply")):
        section = f".nova{i}"
        part = root / f"{kind}{i}.o"
        command(
            "objcopy",
            "--set-section-alignment",
            ".text=1",
            "--rename-section",
            ".text=" + section,
            "--rename-section",
            f".rodata.str1.1=.names{i},alloc,load,readonly,data,contents",
            "--redefine-sym",
            "fn_apply=" + name,
            obj,
            part,
        )
        entries.append((part, at, size, sha(obj.read_bytes())))
    return entries


def cases():
    for cc, t in product(m.TOOLS, m.TASKS):
        for contrast in ("base-carry", "base-builtin", "python-base"):
            if contrast == "python-base" and t != "C":
                continue
            yield cc, t, contrast


def prepare(root, folder):
    tool = root / "emit"
    arithmetic_host.build(tool, loops=True)
    apps = {}
    docs = m.inputs()
    cache = {}
    with (folder / "build.csv").open("x") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(BUILD)
        for cc, t, contrast in cases():
            src = docs[t, "hand"]
            sides = contrast.split("-")
            if (cc, t) not in cache:
                raw = emit_check.compile_source(tool, src)
                versions = {k: add_check.preamble(k) + raw for k in add_check.FORMS}
                if t == "C":
                    versions["python"] = v.check(src)
                cache[cc, t] = {
                    k: sections(root, cc, unit, f"{cc}{t}{k}")
                    for k, unit in versions.items()
                }
            for shift, roles in product((0, 64), SLOTS):
                key = cc, t, contrast, shift, roles
                exe = root / "-".join(map(str, key))
                options = []
                for i, k in enumerate(roles):
                    obj, off, _, _ = cache[cc, t][sides[k == "B"]][i]
                    options.extend(
                        [
                            f"-Wl,--section-start=.nova{i}={slot(i, shift) - off:#x}",
                            f"-Wl,--section-start=.names{i}={0x710000 + 1024 * i:#x}",
                            obj,
                        ]
                    )
                command(cc, *FLAGS, "-no-pie", NATIVE / "paired.c", *options, "-o", exe)
                assert command(exe) == m.judge.expected(t)
                addresses = []
                sizes = []
                code = []
                hashes = []
                for i, k in enumerate(roles):
                    obj, off, size, digest = cache[cc, t][sides[k == "B"]][i]
                    address, length = symbol(exe, ("ref", "fn_apply")[i])
                    assert address == slot(i, shift) and size == length, (
                        key,
                        i,
                        off,
                        address,
                        slot(i, shift),
                        size,
                        length,
                    )
                    command(
                        "objcopy",
                        "-O",
                        "binary",
                        "-j",
                        f".nova{i}",
                        exe,
                        root / "section",
                    )
                    section = (root / "section").read_bytes()
                    assert off + size <= len(section) < 960
                    addresses.append(address)
                    sizes.append(size)
                    hashes.append(digest)
                    code.append(sha(section[off : off + size]))
                dis = command("objdump", "-d", exe).decode()
                for name in ("sample_c", "sample_other"):
                    match = re.search("<" + name + r">:\n(.*?)\n\n", dis, re.S)
                    assert match and re.search(r"callq?\s+\*", match[1])
                digest = sha(exe.read_bytes())
                writer.writerow(
                    [
                        *key,
                        sha(src.encode()),
                        *hashes,
                        *addresses,
                        *sizes,
                        *code,
                        digest,
                    ]
                )
                apps[key] = exe, digest
            print("built", cc, t, contrast, flush=True)
    return apps


def matrix(folder):
    keys = [
        (*case, shift, roles)
        for case in cases()
        for shift, roles in product((0, 64), SLOTS)
    ]
    entries = {}
    docs = m.inputs()
    rows = series.read(folder / "build.csv", BUILD)
    for r, key in zip(rows, keys, strict=True):
        cc, t, contrast, shift, roles = key
        assert key == (r["cc"], r["task"], r["contrast"], int(r["offset"]), r["roles"])
        assert r["source"] == sha(docs[t, "hand"].encode())
        assert len(r["sha"]) == 64
        for i, k in enumerate(roles):
            kind = contrast.split("-")[k == "B"]
            side = ("left", "right")[i]
            assert int(r[side + "_addr"]) == slot(i, shift)
            size = int(r[side + "_size"])
            assert 0 < size < 768
            ident = (cc, t, kind)
            obj = r[side + "_obj"]
            code = r[side + "_code"]
            assert len(obj) == len(code) == 64
            assert entries.setdefault(ident, (obj, size)) == (obj, size)
            assert entries.setdefault((ident, i, shift), code) == code
    return keys, entries


def run(folder, build_only=False):
    assert os.sched_getaffinity(0) == {0} or build_only
    folder.mkdir()
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        apps = prepare(root, folder)
        keys, _ = matrix(folder)
        assert list(apps) == keys
        if build_only:
            return
        host = {
            "core": 0,
            "seeds": SEEDS,
            "platform": platform.platform(),
            "revision": command("git", "-C", v.HERE, "rev-parse", "HEAD")
            .decode()
            .strip(),
            "model": next(
                s.split(":")[1].strip()
                for s in Path("/proc/cpuinfo").read_text().splitlines()
                if s.startswith("model name")
            ),
        }
        for cc in m.TOOLS:
            host[cc] = command(cc, "--version").decode().splitlines()[0]
        (folder / "host.json").write_text(json.dumps(host, indent=2) + "\n")
        for seed in SEEDS:
            with (folder / f"{seed}.csv").open("x") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(RAW)
                for key in series.order(keys, seed):
                    exe, digest = apps[key]
                    assert sha(exe.read_bytes()) == digest
                    *pairs, last = (
                        command("sh", "-c", '"$1" "$2"; exit $?', "_", exe, str(seed))
                        .decode()
                        .splitlines()
                    )
                    assert len(pairs) == 48
                    for j, line in enumerate(pairs):
                        w.writerow([*key, j, *line.split(), *last.split()])
                    f.flush()
                    print("sample", seed, *key, flush=True)


def audit(folder):
    host = json.loads((folder / "host.json").read_text())
    assert host["core"] == 0 and host["seeds"] == list(SEEDS)
    keys, entries = matrix(folder)
    scores = {}
    for seed in SEEDS:
        rows = series.read(folder / f"{seed}.csv", RAW)
        assert len(rows) == len(keys) * 48
        for i, key in enumerate(series.order(keys, seed)):
            cc, t, contrast, shift, roles = key
            checksum = sum(m.judge.expected(t))
            for rev in (0, 1):
                values = []
                for j in range(rev, 48, 2):
                    r = rows[48 * i + j]
                    assert key == (
                        r["cc"],
                        r["task"],
                        r["contrast"],
                        int(r["offset"]),
                        r["roles"],
                    )
                    assert int(r["pair"]) == j and int(r["reverse"]) == rev
                    assert (
                        int(r["checksum"]) == checksum
                        and 0 < int(r["peak_kib"]) <= 32768
                    )
                    left, right = int(r["left_ns"]), int(r["right_ns"])
                    assert min(left, right) > 0
                    values.append(left / right if roles == "BA" else right / left)
                scores[key, seed, rev] = median(values)
                print(
                    "quartiles",
                    *key,
                    seed,
                    rev,
                    *[round(x, 5) for x in quantiles(values, method="inclusive")],
                )
    for case in cases():
        cc, t, contrast = case
        first, second = [entries[cc, t, k] for k in contrast.split("-")]
        controls = []
        ratios = []
        for shift, seed, rev in product((0, 64), SEEDS, (0, 1)):
            aa, ab, ba, bb = [scores[(*case, shift, r), seed, rev] for r in SLOTS]
            controls.extend((aa, bb))
            ratios.append(sqrt(ab * ba))
        print(
            "summary",
            *case,
            first[1],
            second[1],
            "same" if first == second else "different",
            *[
                round(x, 5)
                for group in (controls, ratios)
                for x in (min(group), median(group), max(group))
            ],
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    opt = ArgumentParser()
    mode = opt.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", type=Path)
    mode.add_argument("--match", type=Path)
    mode.add_argument("--build-only", type=Path)
    args = opt.parse_args()
    if args.build_only:
        run(args.build_only, True)
    else:
        if args.new:
            run(args.new)
        audit(args.match or args.new)
