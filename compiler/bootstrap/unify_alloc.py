"""Reissue the 22 cost cases and vary token density without timing either path."""
from argparse import ArgumentParser
import csv
from pathlib import Path
from shutil import copyfile
import subprocess as sp
import sys
from tempfile import TemporaryDirectory, TemporaryFile

from unify_check import HERE, FLAG, collect, invoke, phase_names
from unify_cost import CC, PROFILES, inputs, validate


def build(d, args, docs, unified, *, split=False):
    d.mkdir()
    kit = args.kit
    if unified:
        collect(d, kit, args.profile, args.cc, smoke=True, split=split)
        source = (d/"generator.nova").read_bytes()
        assert source==docs[args.profile+("_split" if split else "_unified")][0]
    else:
        copyfile(HERE/"emit_driver.c", d/"emit_driver.c")
        source = docs[args.profile+"_src"][0]
    for name in ("probe_arrays.h", "emit_diagnostics.h", "bridge.c", "unify_alloc.c"):
        copyfile(HERE/name, d/name)
    code, body, _ = invoke(kit/"emit", source, FLAG)
    assert code==0 and all((s.encode() in body)==unified for s in phase_names(split))
    (d/"lexer.c").write_bytes((kit/"prefix.h").read_bytes()+body)
    sp.run([args.cc, "-std=c11", "-O2", "-fPIC", "-DEMIT_MODE=13", "-DEMIT_RECORDS=1",
            "unify_alloc.c", "-o", "emit"], cwd=d, check=True, timeout=180)
    return d/"emit"


def point(exe, raw, expected, *limits, detail=False):
    with TemporaryFile() as log:
        fd = log.fileno()
        p = sp.run([exe, FLAG, *limits], input=raw, capture_output=True, timeout=30,
                   pass_fds=(fd,), env={"PATH":"", "ALLOC_FD":str(fd), "SHAPES":str(int(detail))})
        assert (p.returncode, p.stdout, p.stderr)==expected, (exe, raw[:32], p.stderr[:240])
        log.seek(0)
        tokens, calls, total, peak, *sizes = map(int, log.read().split())
    if detail:
        assert len(sizes) == calls and sum(sizes) == total
        return tokens, peak, sizes
    assert not sizes
    return tokens, calls, total, peak


def run(root, args):
    sp.run(["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"], cwd=args.kit, check=True)
    docs = inputs()
    old = build(root/"original", args, docs, False)
    new = build(root/"unified", args, docs, True)
    for size in (1024, 131072):
        for count in (1, size//8, size//2, size):
            docs[f"dense_{size}_{count}"] = (b"?"*count).ljust(size), "E_SYNTAX"

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("profile cc input bytes tokens calls_a sum_a peak_a calls_b sum_b peak_b delta".split())
    for name, (raw, code) in docs.items():
        expected = invoke(args.kit/"emit", raw, FLAG)
        validate(raw, code, "emit", expected)
        a = point(old, raw, expected)
        b = point(new, raw, expected)
        tokens = a[0]
        size = len(raw)
        assert tokens==b[0], (name, a, b)
        if name in ("oversize", "utf8"):
            assert a==b==(0, 0, 0, 0)
        else:
            assert 0<tokens<=size+2 and a[1] in (16,19) and b[1]==19
            assert 0<a[3]<=a[2] and 0<b[3]<=b[2]
        if name.startswith("dense_"):
            assert tokens==raw.count(b"?")+2
            common = 40*(size+2) + 288*tokens + 8*(size+32*size+256)
            x, y = common+80, common+160*tokens
            assert a[1:]==(16,x,x) and b[1:]==(19,y,y), (name, x, y, a, b)
        writer.writerow((args.profile, args.cc, name, size, tokens, *a[1:], *b[1:], b[3]-a[3]))


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("kit", type=Path)
    parser.add_argument("--cc", choices=CC, default="gcc")
    parser.add_argument("--profile", choices=PROFILES, default="owner")
    args = parser.parse_args()
    args.kit = args.kit.resolve(strict=True)
    if not __debug__:
        parser.error("keep assertions")
    with TemporaryDirectory() as work:
        run(Path(work), args)
