"""Hold the handle encoding fixed, vary only Store cell stride."""
import csv
import random
import statistics
import subprocess as sp
import sys
import tempfile
from pathlib import Path

from layouts import CC, DRIVER, HERE, build, inputs, layout, model


def run(d):
    cases = [(a, model(*a)) for a in inputs()] + [((5000000, 1741, 7), 339602863)]
    apps = {}
    for trial in (1, 2):
        name = f"bind{trial}"
        build(HERE / f"entity/access/{name}.nova", d, compact=False)
        original = (d / "q.c").read_text()
        for m in ("base", "local8", "padded"):
            path = d / f"{name}-{m}"
            path.mkdir()
            code = layout(name, original, "local8" if m == "padded" else m)
            if m == "padded":
                code = code.replace("bool live;", "bool live; unsigned char pad[16];")
            stride = 48 if m == "local8" else 64
            code += f'\n_Static_assert(sizeof(Slot_Store_0_Job)=={stride},"stride");\n'
            src = path / "variant.c"
            src.write_text(code + "size_t run(size_t a,size_t b,size_t c){return fn_run(a,b,c);}")
            f = build(src, path)
            for args, expected in cases:
                if f(*args) != expected:
                    raise ValueError((name, m, args))
            exe = path / "app"
            sp.run(CC + ["-x", "c", "-", "-o", exe], input=code+DRIVER, text=True, check=True)
            apps[trial,m] = exe
    rng = random.Random(3738)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("width trial round mode ns hash".split())
    for width in (4096, 16384):
        times = {}
        for r in range(21):
            hashes = set()
            for i in rng.sample([1, 2], 2):
                for m in rng.sample(["base", "local8", "padded"], 3):
                    ns, h = map(int, sp.check_output(
                        [apps[i,m], str(width), str(617 + r)]).split())
                    times[i,m,r] = ns
                    hashes.add(h)
                    out.writerow([width,i,r,m,ns,h])
            if len(hashes) != 1:
                raise ValueError((width,r))
        for i in (1,2):
            for m, ref in [("local8","base"), ("padded","base"), ("padded","local8")]:
                ratios = [times[i,m,r]/times[i,ref,r] for r in range(21)]
                print(width,i,m,ref,round(100*(statistics.median(ratios)-1),2),
                      sum(x < 1 for x in ratios),file=sys.stderr)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
