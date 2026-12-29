"""Use the published Queue driver and score every compilable submission on its own revision."""
from argparse import ArgumentParser
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory
from time import monotonic_ns

from round import HERE, RETRY, judge, build
from cards import digest
from collect import transcript
from forge import adapter, FAST, SAN
from qualify import judge as execute
from records import save_csv
from wq_seal import verify


def compile_nova(dest, raw, san=False):
    mode = "base" if judge(raw,"base") == "ok" else "elseif"
    reference = build(raw.decode(), mode)
    assert reference == build(raw.decode(), "elseif")
    flags = SAN if san else FAST
    with TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp)
        def run(*cmd):
            start = monotonic_ns()
            sp.run(cmd, cwd=folder, check=True, timeout=90)
            return monotonic_ns()-start
        (folder/"solution.nova").write_bytes(raw)
        gen = run("python3","-BS",HERE/"emit.py",mode,"solution.nova","solution.c")
        assert (folder/"solution.c").read_text() == reference
        (folder/"solution.c").write_text(reference+"\n"+adapter("Q", True))
        unit = run("gcc","-std=c11",*flags,"-DNOVA_CAP=16384","-c","solution.c","-o","solution.o")
        if san:
            symbols = sp.check_output(["nm","-u","solution.o"],cwd=folder)
            assert b"__asan_report_" in symbols and b"__ubsan_handle_" in symbols
        (folder/"driver.c").write_bytes((RETRY/"driver.c").read_bytes())
        drv = run("gcc","-std=c11",*flags,"-c","driver.c","-o","driver.o")
        link = run("gcc",*([*SAN,"-no-pie"] if san else []),"driver.o","solution.o",
                   "-lm","-ldl","-pthread","-o","exec")
        (folder/"exec").rename(dest)
        return dict(sha=digest(dest.read_bytes()), bytes=dest.stat().st_size,
                    build_ns=gen+unit+drv+link, emit_ns=gen, unit_ns=unit, driver_ns=drv, link_ns=link)


def audit(vectors, output):
    verify()
    files, attempts, costs, solutions = transcript()
    output.mkdir()
    save_csv(output/"actions.csv", costs)
    save_csv(output/"attempts.csv", attempts)
    with (output/"checks.jsonl").open("x") as out, TemporaryDirectory() as work:
        for i, ((task, b, sha), src) in enumerate(files.items()):
            checks = {}
            for mode in ("native","asan_ubsan"):
                exe = Path(work)/mode
                compile_nova(exe,src,san=mode!="native")
                checks[mode] = execute(exe,task,b,vectors)
                exe.unlink()
            print(json.dumps([task,b,sha,checks]),file=out,flush=True)
            print(i+1,len(files),b,sha[:12],all(set(m.values()) == {"ok"} for m in checks.values()),flush=True)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("vectors", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    if not __debug__:
        p.error("keep assertions")
    audit(args.vectors, args.output)
