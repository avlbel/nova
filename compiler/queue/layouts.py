"""Offline representation study for two audited single-store Nova queues."""
import csv
import hashlib
import random
import re
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from rechecks import AUDIT, CC, DRIVER, HERE, build, inputs, model

MODES = ("base", "packed", "local8", "local4", "soa", "array")
LINK = "typedef struct { uint32_t owner, slot, generation; } NLink;"


def columns(c):
    # One mmap-backed Store at mark zero. Seven tightly adjacent arrays.
    fields = [("size_t", "key"), ("size_t", "id"), ("NLink", "dep"),
              ("NLink", "prev"), ("NLink", "next"),
              ("uint32_t", "generation"), ("bool", "live")]
    ptrs = "".join(f"{t} *{f};\n" for t, f in fields)
    setup = "unsigned char *p = (unsigned char *)v.data;\n"
    for t, f in fields:
        setup += f"v.{f}=({t} *)p; p+=capacity*sizeof({t});\n"
    c = c.replace("uint32_t owner;\n} Store", ptrs + "uint32_t owner;\n} Store")
    c = c.replace("memset(v.data, 0, capacity * sizeof(Slot_Store_0_Job));",
                  setup + "memset(v.data, 0, p-(unsigned char *)v.data);")
    c = c.replace("s->data[h.slot].live", "s->live[h.slot]").replace(
        "s->data[h.slot].generation", "s->generation[h.slot]")
    c = re.sub(r"    (const )?Slot_Store_0_Job \*slot = &s->data\[k\];\n", "", c)
    c = c.replace("slot->live", "s->live[k]").replace("slot->generation", "s->generation[k]")
    c = c.replace("slot->value = value;", "\n".join(
        f"s->{f}[k]=value.f_{f};" for _, f in fields[:5]))
    access = r"v_jobs\.data\[\((t\d+)\)\.slot\]\.value"
    c = re.sub(access + r"\.f_(next|prev)", r"v_jobs.\2[\1.slot]", c)
    def snapshot(m):
        return "(S_Job){" + ",".join(
            f"v_jobs.{f}[{m[1]}.slot]" for _, f in fields[:5]) + "}"
    return re.sub(access, snapshot, c)


def layout(name, c, mode):
    if hashlib.sha256(c.encode()).hexdigest() != AUDIT[name] or name not in ("bind1", "bind2"):
        raise ValueError("review store provenance before changing the allowlist")
    if mode == "base":
        return c
    if mode == "soa":
        return columns(c)
    if mode == "packed":
        c = c.replace(LINK, "typedef struct { uint16_t owner, slot; uint32_t generation; } NLink;")
        return c.replace("v.owner = fresh(site);", """v.owner = fresh(site);
    check(capacity <= 65536 && v.owner <= UINT16_MAX, "packed limit", site);""")
    # All handles originate in this invocation, from one store, and never escape.
    c = c.replace("h.owner == s->owner && ", "").replace("(NLink){s->owner, ", "(NLink){")
    if mode == "local8":
        return c.replace(LINK, "typedef struct { uint32_t slot, generation; } NLink;")
    if mode != "local4":
        raise ValueError(mode)
    c = c.replace(LINK, "typedef struct { unsigned slot:14, generation:18; } NLink;")
    c = c.replace("v.owner = fresh(site);", """v.owner = fresh(site);
    check(capacity <= 16384, "local limit", site);""")
    return c.replace("slot->generation < UINT32_MAX", "slot->generation < 262143")


def report(rows, modes):
    for w in (32, 4096, 16384):
        for i in (1, 2):
            a = {(r, m): ns for width, k, r, m, ns, h in rows if (width, k) == (w, i)}
            for m in modes:
                ratios = [a[r, m] / a[r, "base"] for r in range(21)]
                print(w, i, m, round(statistics.median(a[r,m] for r in range(21))/1e6, 3),
                      round(100*(statistics.median(ratios)-1), 2),
                      sum(x < 1 for x in ratios), file=sys.stderr)


def run(d, modes=MODES, transform=layout):
    cases = [(a, model(*a)) for a in inputs()] + [((5000000, 1741, 7), 339602863)]
    apps = {}
    for i in (1, 2):
        name = f"bind{i}"
        source = HERE / f"entity/access/{name}.nova"
        if transform is not None:
            build(source, d, compact=False)
            original = (d / "q.c").read_text()
        for m in modes:
            path = d / f"{name}-{m}"
            path.mkdir()
            src = HERE / f"solutions/nova{i}/queue.nova"
            if transform is None and m != "array":
                src = source
            elif m != "array":
                src = path / "variant.c"
                src.write_text(transform(name, original, m) +
                               "\nsize_t run(size_t a,size_t b,size_t c){return fn_run(a,b,c);}\n")
            f = build(src, path, compact=m != "base")
            for args, expected in cases:
                if f(*args) != expected:
                    raise ValueError((name, m, args))
            code = (path / "q.c").read_text() if src.suffix == ".nova" else src.read_text()
            if m == "auto" and "NLocalLink" not in code:
                raise ValueError(f"{name} unexpectedly used the ordinary layout")
            exe = path / "app"
            sp.run(CC + ["-x", "c", "-", "-o", exe], input=code + DRIVER, text=True, check=True)
            apps[i,m] = exe
            print(name, m, "passed", file=sys.stderr)
    rng = random.Random(5102)
    rows = []
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("width trial round mode ns hash".split())
    for width in (32, 4096, 16384):
        for r in range(21):
            hashes = set()
            for i in rng.sample([1, 2], 2):
                for m in rng.sample(modes, len(modes)):
                    ns, h = map(int, sp.check_output(
                        [apps[i,m], str(width), str(617 + r)]).split())
                    hashes.add(h)
                    rows.append((width, i, r, m, ns, h))
                    out.writerow(rows[-1])
            if len(hashes) != 1:
                raise ValueError((width, r))
    report(rows, modes)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        if sys.argv[1:] == ["--compiler"]:
            run(Path(tmp), ("base", "auto", "array"), transform=None)
        else:
            run(Path(tmp))
