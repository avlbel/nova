"""Slide two existing objects without recompiling. One fixed module, Linux x86-64."""
from argparse import ArgumentParser
from dataclasses import dataclass
import os
from pathlib import Path
from random import Random
import re
import resource
import subprocess as sp
from tempfile import TemporaryDirectory

import usize_factors as f
from usize_compact import DRIVER, NOVA, HERE, samples, check, invoke
from usize_report import details
from runtime import Study, digest, read, ratios
from versus_c.residue.series import Case

OFFSETS = (0, 16, 32, 48)
TYPES = {"b": "both", "i": "ir_both"}
BASE = {"b": 0x1a60, "i": 0x1a10}
ORDERS = ("131071-regular", "131071-random")
PAIRS = tuple((k + "32", k + str(j)) for k in TYPES for j in OFFSETS) + tuple(
    ("b" + str(j), "i" + str(j)) for j in OFFSETS)
START = bytes.fromhex("48 83 c6 02 49 39 f0 0f 84")


@dataclass(frozen=True)
class Module:
    mode: str
    text: str = NOVA

    def generate(self):
        return f.Kernel(self.text, TYPES[self.mode[0]]).generate()


def loop(exe):
    dump = sp.check_output(["objdump", "-d", "-Mintel", "--disassemble=fn_work", exe], text=True)
    words = {}
    for addr, data in re.findall(r"^\s*([0-9a-f]+):\s*((?:[0-9a-f]{2} )+)", dump, re.M):
        for i, byte in enumerate(bytes.fromhex(data)):
            words[int(addr, 16) + i] = byte
    data = bytes(words[i] for i in range(min(words), max(words) + 1))
    assert data.count(START) == 1
    begin = data.index(START)
    code = data[begin:begin + 48]
    assert len(code) == 48 and code.endswith(bytes.fromhex("eb d0"))
    return min(words) + begin, code.hex()


def audit(rows):
    assert [r["mode"] for r in rows] == [k + str(j) for k in TYPES for j in OFFSETS]
    loops = {}
    for row in rows:
        mode = row["mode"]
        k, offset = mode[0], int(mode[1:])
        loc, pad = int(row["address"]), int(row["pad"])
        assert pad in OFFSETS and loc == BASE[k] + pad and loc % 64 == offset
        assert row["tool"] == "clang" and row["case"] == "half"
        for sub in ("first", "repeat"):
            ref, = (r for r in read(f.ROOT / sub / "builds.csv")
                    if (r["case"], r["tool"], r["mode"]) == ("half", "clang", TYPES[k]))
            for name in ("source", "payload", "obj", "assembly"):
                assert ref[name] == row[name]
            if not pad:
                assert ref["binary"] == row["binary"]
        raw = bytes.fromhex(row["loop"])
        assert raw.startswith(START) and raw.endswith(b"\xeb\xd0") and len(raw) == 48
        assert loops.setdefault(k, raw) == raw
    assert [j for j in range(48) if loops["b"][j] != loops["i"][j]] == [9]


def build(tmp):
    paths, rows = {}, {}
    for k, kind in TYPES.items():
        folder = tmp / k
        kernel = f.Kernel(NOVA, kind)
        ref = f.t.build(folder, "clang", kernel, False, DRIVER)
        for pad in OFFSETS:
            if not pad:
                exe = folder / "app"
            else:
                exe = folder / f"pad{pad}"
                asm = f'.text\n.fill {pad},1,0x90\n.section .note.GNU-stack,"",@progbits\n'
                sp.run(["gcc", "-c", "-x", "assembler", "-", "-o", "pad.o"],
                       cwd=folder, input=asm.encode(), check=True)
                sp.run(["gcc", *f.runtime.FLAGS, "-std=c11", "driver.c", "pad.o", "work.o",
                        "-lm", "-ldl", "-lpthread", "-o", exe], cwd=folder, check=True)
            addr, body = loop(exe)
            tag = k + str(addr % 64)
            f.verify(exe, kernel)
            assert digest((folder / "work.o").read_bytes()) == ref["obj"]
            paths["half", "clang", tag] = exe
            # The assembly field identifies the base object. The loop field comes from each ELF.
            rows[tag] = dict(ref, mode=tag, case="half", pad=pad, address=addr, loop=body,
                             size=exe.stat().st_size, binary=digest(exe.read_bytes()))
    ordered = [rows[k + str(j)] for k in TYPES for j in OFFSETS]
    audit(ordered)
    return paths, ordered


class Offset(Study):
    invoke = staticmethod(invoke)

    def metadata(self, cpu):
        env = f.Factors.metadata(self, cpu)
        env["versions"]["ld"] = sp.check_output(["ld", "--version"], text=True).splitlines()[0]
        return env

    def programs(self):
        for tag, kernel in self.cases["half"].kernels.items():
            yield ("half", "clang", tag), kernel

    def schedule(self):
        rng = Random(self.seed)
        keys = [(s, a, b) for s in ORDERS for a, b in PAIRS]
        flips = {}
        for key in keys:
            bits = [0, 1] * 16
            rng.shuffle(bits)
            flips[key] = bits
        for i in range(self.rounds):
            rng.shuffle(keys)
            for j, (s, a, b) in enumerate(keys):
                yield dict(round=i, position=j, case="half", tool="clang", order=s,
                           a=a, b=b, flip=flips[s, a, b][i])


def report(study, root):
    assert (root / "SHA256SUMS").read_text() == f.manifest(root)
    audit(read(root / "builds.csv"))
    groups = study.replay(root)
    assert len(groups) == 24 and sum(map(len, groups.values())) == 768
    ok = True
    print("seed", study.seed, "pairs", 768)
    for key, rows in sorted(groups.items()):
        details(key, rows, 16)
        mid, _, _, ba, ab = ratios(rows)
        order, a, b = key[2:]
        if a == b and not .95 <= mid <= 1.05:
            print("noise", *key)
        if order == ORDERS[0] and a[0] == b[0] and b.endswith("16"):
            ok &= max(mid, ba, ab) <= .90
    print("offset 16/32", ok)
    return ok


def main():
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true")
    action.add_argument("--new", type=Path)
    action.add_argument("--parent", type=Path, default=HERE / "usize-offset")
    args = parser.parse_args()
    if not __debug__:
        parser.error("keep assertions")
    f.presuppositions()
    with TemporaryDirectory() as work:
        if args.new or args.check:
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            if args.new:
                assert len(os.sched_getaffinity(0)) == 1
                args.new.mkdir()
            paths, rows = build(Path(work))
        verdict = []
        for sub, seed in zip(("first", "repeat"), f.t.SEEDS, strict=True):
            data = {n: v for n, v in samples(4, seed) if n in ORDERS}
            assert len(data) == 2 and all(r == 16 for _, _, r in data.values())
            kernels = {k + str(j): Module(k + str(j)) for k in TYPES for j in OFFSETS}
            study = Offset({"half": Case(kernels, data, PAIRS, f.verify)}, seed, 32, DRIVER)
            root = (args.new or args.parent) / sub
            if args.new or args.check:
                for exe in paths.values():
                    for xs, ys, _ in data.values():
                        assert check(exe, xs, 2)[0] == ys
                if args.check:
                    print("checked", len(paths), seed)
                    continue
                study.run(root, paths, rows)
                (root / "SHA256SUMS").write_text(f.manifest(root))
            verdict.append(report(study, root))
        if verdict:
            print("both series", all(verdict))


if __name__ == "__main__":
    main()
