"""One first call in each fresh process. Count minor faults around that call."""

from array import array
from functools import partial
import json
import os
from statistics import median
import subprocess as sp
import sys

from frame_calls import apps
from frames import (
    HERE,
    label,
    keys,
    sample,
    verify,
    Case,
    Study,
    read,
    match,
    ratios,
    band,
)
from versus_c.calls.measure import environment, write
from versus_c.residue.kernels import digest

ROOT = HERE / "frame_cold"
FORMS = ((1024, False, False), (1024, True, True), (1009, True, True))
PAIRS = (
    ("fused", "fused"),
    ("fused", "probe"),
    ("fused", "ready"),
    ("fused", "split"),
    ("ready", "split"),
)
DRIVER = keys.DRIVER.replace(
    b"#include <stdint.h>", b"#include <stdint.h>\n#include <sys/resource.h>"
)
DRIVER = DRIVER.replace(
    b"    batch(n,a,out);\n    uint64_t begin",
    b"""    int cold=argc==4;
    struct rusage before,after;
    if(cold) {
        if(reps!=1) abort();
        (void)stamp();
        if(getrusage(RUSAGE_SELF,&before)) abort();
    } else batch(n,a,out);
    uint64_t begin""",
).replace(b"if(argc!=3 ||", b"if((argc!=3 && argc!=4) ||")
DRIVER = DRIVER.replace(
    b"    if(memcmp(a,backup",
    b"""    if(cold){
        if(getrusage(RUSAGE_SELF,&after)) abort();
        fprintf(stderr,"%ld ",after.ru_minflt-before.ru_minflt);
    }
    if(memcmp(a,backup""",
)
assert DRIVER.count(b"getrusage(") == 2


def first(path, xs, ys):
    run = sp.run(
        [path, "4", "1", "cold"],
        input=array("Q", xs).tobytes(),
        cwd=path.parent,
        check=True,
        timeout=30,
        capture_output=True,
        env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"),
    )
    assert run.stdout == array("Q", ys).tobytes()
    faults, ns, peak = map(int, run.stderr.split())
    assert faults >= 0 and min(ns, peak) > 0
    return ns, peak, faults


class Cold(Study):
    def prepare(self, tmp, sanitize=False, inspect=False):
        paths, builds = super().prepare(tmp, sanitize, inspect)
        for (case, _, _), path in paths.items():
            for xs, ys, reps in self.cases[case].samples.values():
                assert reps == 1
                first(path, xs, ys)
        return paths, builds

    def run(self, root, paths, builds):
        cpu = min(os.sched_getaffinity(0))
        os.sched_setaffinity(0, {cpu})
        env = environment(cpu)
        env.update(
            seed=self.seed,
            rounds=self.rounds,
            driver=digest(self.driver_bytes),
            page_size=os.sysconf("SC_PAGE_SIZE"),
        )
        root.mkdir()
        (root / "env.json").write_text(json.dumps(env, indent=2) + "\n")
        write(root / "inputs.csv", list(self.inputs()))
        write(root / "builds.csv", builds)
        rows = []
        for plan in self.schedule():
            if plan["position"] == 0:
                print("round", plan["round"] + 1, flush=True, file=sys.stderr)
            key, tool = plan["case"], plan["tool"]
            xs, ys, _ = self.cases[key].samples[plan["order"]]
            result = {}
            for side in "ba" if plan["flip"] else "ab":
                result[side] = first(paths[key, tool, plan[side]], xs, ys)
            x, p, fa = result["a"]
            y, q, fb = result["b"]
            rows.append(
                dict(plan, ns_a=x, ns_b=y, peak_a=p, peak_b=q, faults_a=fa, faults_b=fb)
            )
        write(root / "timing.csv", rows)

    def report(self, root):
        groups = self.replay(root)
        faults = {}
        for r in read(root / "timing.csv"):
            key = tuple(r[k] for k in ("case", "tool", "order", "a", "b"))
            a, b = int(r["faults_a"]), int(r["faults_b"])
            assert min(a, b) >= 0
            faults.setdefault(key, []).append((a, b))
        print(
            "pairs",
            sum(map(len, groups.values())),
            "peak KiB",
            max(max(r[3:]) for g in groups.values() for r in g),
        )
        for key, rows in sorted(groups.items()):
            q, *sub = ratios(rows)
            x, y = (median(r[i] for r in rows) / 1000 for i in (0, 1))
            a, b = (median(r[i] for r in faults[key]) for i in (0, 1))
            diff = median(b - a for a, b in faults[key])
            print(
                *key,
                f"{x:.3f}",
                f"{y:.3f}",
                f"{(q - 1) * 100:+.2f}",
                band(sub),
                a,
                b,
                diff,
                "hit" if diff >= 400 and q >= 1.20 else "-",
            )


def suite():
    cases = {}
    for form in FORMS:
        data = {
            f"{n}-{keys.ORDERS[o]}": (*sample(form, n, o), 1)
            for n in (31, 1000000)
            for o in (0, 2)
        }
        kernels = {
            k: v
            for k, v in apps(form).items()
            if k in ("fused", "probe", "ready", "split")
        }
        cases[label(*form)] = Case(kernels, data, PAIRS, partial(verify, form))
    return Cold(cases, 201267, 32, DRIVER)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    if "--verdict" in sys.argv:
        suite().report(ROOT)
    elif "--match" in sys.argv:
        match(suite(), ROOT)
    else:
        suite().cli(ROOT)
