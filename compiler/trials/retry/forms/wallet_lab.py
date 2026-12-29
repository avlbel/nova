"""Private study of flat record calls. No command line switch in Nova."""
from pathlib import Path
import sys
import re
import subprocess as sp
from time import monotonic_ns

HOME = Path(__file__).resolve().parent
RETRY = HOME.parent
sys.path[:0] = [str(RETRY), str(RETRY.parents[1])]
from carry_calls import emit, FORCE
from slot_update import SlotCompiler
from cards import digest, COMPILER
from forge import adapter, FAST, SAN, CHECK_ENV, build as ordinary
from records import capture, table
from vectors import read

CC = ("gcc", "clang")
ARMS = ("inplace", "value", "stock", "bridge", "clone", "slot", "slot_inline")
N = 3
PARTS = ("short", "wide")


def inputs():
    files = capture()[0]
    unique = [(b,raw) for (t,b,sha),raw in files.items() if t=="W" and b>=0]
    assert len(unique)==6 and set(dict(unique)) == set(range(6))
    return dict(unique)


def expanded():
    # Keep one input. Each repetition computes a fresh state, writes its own output.
    driver = (RETRY / "driver.c").read_text()
    assert driver.count("rows * FIELDS") == 4
    a = driver.index("    for (size_t i", driver.index("uint64_t begin ="))
    driver = driver[:a] + f"    for (size_t pass = 0; pass < {N}; ++pass)\n" + driver[a:]
    return driver.replace("rows * FIELDS", f"{N} * rows * FIELDS").replace(
        "out + FIELDS*i", "out + FIELDS*(pass*rows+i)")


def native_sources(block):
    units = {}
    for name in ARMS[:2]:
        # Same macro substitution and adapter as the live trial.
        from cards import config
        ttl, daily = config("W", block)
        units[name] = f"#define TTL {ttl}\n#define DAILY {daily}\n"
        units[name] += (RETRY / "native" / (name+".c")).read_text()+"\n"+adapter("W")
    return units


def nova_source(raw, name):
    text = raw.decode()
    bridge = adapter("W", True)
    if name.startswith("slot"):
        comp = SlotCompiler(text,opt_ranges=True)
        src = comp.build(library=True)
        assert comp.slots["apply_event"] == ("Wallet",True)
        count = len(comp.slots)
        saves = sum(comp.snapshots.values())
        if name == "slot_inline":
            src, n = re.subn(r"^static (?=\w+ slot_\w+\()", FORCE, src, flags=re.M)
            assert n == count
        return src+"\n"+bridge, f"{count} private / {saves} snapshot"
    mode = "base" if name=="stock" else name
    # Deliberately keep the extra LF from the unchanged public adapter.
    src, plan = emit(text,bridge,mode=mode)
    assert bool(plan) == (mode!="base")
    idx = src.rindex("void trial(")
    if name=="bridge":
        idx = src.rindex("__attribute__((flatten)) ",0,idx)
    return src[:idx]+"\n"+src[idx:], str(plan)


def command(root, *args):
    p = sp.run(args,cwd=root,check=True,capture_output=True,timeout=100)
    return p.stdout.decode()


def build(root, cc, name, src, san=False, original=False):
    flags = SAN if san else FAST
    wd = root
    (wd/"solution.c").write_text(src)
    (wd/"driver.c").write_text((RETRY/"driver.c").read_text() if original else expanded())
    start = monotonic_ns()
    defs = [] if name in ARMS[:2] else ["-DNOVA_CAP=16384"]
    command(wd,cc,"-std=c11",*flags,*defs,"-c","solution.c","-o","solution.o")
    body = monotonic_ns()-start
    command(wd,cc,"-std=c11",*flags,"-DWALLET","-c","driver.c","-o","driver.o")
    command(wd,cc,*([*SAN,"-no-pie"] if san else []),"driver.o","solution.o",
            "-lm","-ldl","-pthread","-o","exec")
    if san:
        syms = command(wd,"nm","-u","solution.o")
        assert "__asan_report_" in syms and "__ubsan_handle_" in syms
    exports = sorted(line.split()[-1] for line in command(wd,"nm","-g","--defined-only","solution.o").splitlines()
                     if " T " in line)
    stats = command(wd,"size","-A","solution.o").splitlines()
    text = sum(int(s.split()[1]) for s in stats if s.startswith(".text"))
    assert text > 0
    code = (wd/"exec").read_bytes()
    return dict(sha=digest(code), bytes=len(code), text=text, unit_ns=body, source=digest(src.encode()),
                exports=digest("\n".join(exports).encode()), public=len(exports))


def originals():
    return {(r["block"],r["name"] if not r["source"] else "stock"):r["sha"]
            for r in table(RETRY/"measurements/builds-29102.csv")
            if r["task"]=="W" and (r["name"] in ARMS[:2] or r["source"])}
