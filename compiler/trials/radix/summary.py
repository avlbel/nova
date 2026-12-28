"""Descriptive statistics only. Score thresholds use every individual program."""
import json
from statistics import median

import native
from cases import ROOT, TASKS, digest


def show():
    sources = json.loads(native.PROGRAMS.read_text())
    archives = [ROOT / s for s in native.SERIES]
    runs = [native.replay(folder,seed) for folder,seed in zip(archives,native.SEEDS,strict=True)]
    apps = native.matrix()
    builds = [native.read(folder/"builds.csv") for folder in archives]
    meta = [json.loads((folder/"env.json").read_text()) for folder in archives]
    for key in meta[0].keys()-{"seed","inputs","builds","timing"}:
        assert meta[0][key]==meta[1][key],key
    for a,b in zip(*builds,strict=True):
        assert a==dict(b,ns=a["ns"],child_ns=a["child_ns"]),a
    print("verified ELF across series",len(apps))
    print("mode task texts binaries max_med min_med peak_KiB build_ms size_B",
          "series1_random series1_grouped series2_random series2_grouped")
    for mode in (*native.foreign.MODES,*native.NOVA):
        for task in TASKS:
            base = [key for key in apps if key[:2]==(mode,task)]
            if not base:
                continue
            rows = [r for build in builds for r in build if r["mode"]==mode and r["task"]==task]
            assert len(rows)==len(base)*2
            for key in base:
                if mode in native.NOVA:
                    source = sources[task][key[2]]
                    r = next(r for r in rows if int(r["idx"])==key[2])
                    assert digest(source)==r["source"]
            values = [[run[(*k,o)] for k in base] for run in runs for o in native.ORDERS]
            ratios = [r for cell in values for r,_ in cell]
            print(mode,task,len(base),len({r["binary"] for r in rows}),
                  f"{max(ratios):.5f}",f"{min(ratios):.5f}",max(p for cell in values for _,p in cell),
                  f"{median(int(r['ns']) for r in rows)/1e6:.2f}",max(int(r["size"]) for r in rows),
                  *(f"{median(r for r,_ in cell):.5f}" for cell in values))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("use assertions")
    show()
