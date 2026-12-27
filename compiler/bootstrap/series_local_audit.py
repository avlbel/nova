"""Audit Linux mapping lifetime independently of ASan and process peak RSS."""

from argparse import ArgumentParser
from pathlib import Path
import resource
import shutil
import signal
import subprocess as sp
import tempfile

from series_cost import HERE, TAGS, documents


def check(root, kits):
    docs = documents()
    cases = docs["large"] + [docs["small1"][0], (b"?" * 131072, 2), (b"\xff", 2)]
    cases += [docs["large"][1]] * 16
    paths = []
    for i, (raw, _) in enumerate(cases):
        path = root / str(i)
        path.write_bytes(raw)
        paths.append(path)
    sp.run(["bash", "-euc", 'source ./owner_sources.sh; owner_sources "$1"', "sources", root],
           cwd=HERE, check=True)
    for name in ("series_local_audit.c", "series_check.c", "native_check_driver.c",
                 "probe_arrays.h", "bridge.c", "emit_diagnostics.h"):
        shutil.copyfile(HERE / name, root / name)
    reference = None
    for tag in TAGS:
        kit = kits / tag
        body = sp.check_output([kit / "emit"], input=(root / "check.nova").read_bytes(), timeout=30)
        (root / "lexer.c").write_bytes((kit / "prefix.h").read_bytes() + body)
        app = root / tag
        sp.run([tag.split("-")[1], "-std=c11", "-O2", "-pedantic-errors", "-DB4_LOCAL_SCRATCH",
                "series_local_audit.c", "-o", app],
               cwd=root, check=True, timeout=120)
        out = sp.check_output([app, *paths], cwd=root, text=True, timeout=30)
        rows = [tuple(map(int, row.split())) for row in out.splitlines()]
        assert [code for code, _ in rows] == [code for _, code in cases]
        counts = [n for _, n in rows]
        assert min(counts[:4]) > 0 and counts[4] == counts[6] == 0 and counts[5] == 17
        assert counts[7:] == [counts[1]] * 16
        assert reference is None or reference == counts
        reference = counts
        for failure in ("overflow", "map", "unmap"):
            p = sp.run([app, failure], capture_output=True, timeout=10)
            assert p.returncode == -signal.SIGABRT and not p.stdout
        print(tag, "maps", *counts[:7], "repeated", counts[1], "x16, aborts 3")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("use Python without -O")
    opt = ArgumentParser()
    opt.add_argument("kits", type=Path)
    args = opt.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with tempfile.TemporaryDirectory() as work:
        check(Path(work), args.kits.resolve())
