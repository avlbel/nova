"""Медианы отношений B/A в соседних парах. Никакой повторной сборки."""

from statistics import median, quantiles

import runtime
from usize_compact import B4, MODES, ORDERS, PAIRS, SIZES, TASKS


def details(key, rows, reps):
    ratio, first, second, ba, ab = runtime.ratios(rows)
    q1, _, q3 = quantiles([b / a for a, b, *_ in rows], n=4, method="inclusive")
    a, b = [median(r[i] for r in rows) / reps for i in (0, 1)]
    print(*key, f"{a:.3f} {b:.3f}", f"{ratio:.6f} [{q1:.6f},{q3:.6f}]",
          f"{ab:.6f} {ba:.6f} {first:.6f} {second:.6f}",
          max(r[3] for r in rows), max(r[4] for r in rows))


def gate(groups, tool, mode):
    passed = 0
    worst = 0
    for task in TASKS:
        for n in SIZES:
            ok = True
            for order in ORDERS:
                key = (task, tool, f"{n}-{order}", "c", mode)
                rows = groups[key]
                ratio = runtime.ratios(rows)[0]
                peak = max(r[4] for r in rows)
                worst = max(worst, ratio)
                if ratio > 1.10 or peak > 32768:
                    ok = False
                    print("miss", *key, f"{ratio:.6f}", peak,
                          "over 1.25" if ratio > 1.25 else "")
            passed += ok
    accepted = passed >= 8 and worst <= 1.25
    print("gate", tool, mode, f"{passed}/9", f"max {worst:.6f}", accepted)
    return accepted


def report(study, root, groups, verbose):
    print("seed", study.seed, "pairs", sum(map(len, groups.values())))
    print("tool A B median(B/A) min max within_1.10 peak_A_KiB peak_B_KiB")
    for tool in runtime.TOOLCHAINS:
        for a, b in PAIRS:
            cells = [rows for (_, cc, _, x, y), rows in groups.items()
                     if (cc, x, y) == (tool, a, b)]
            values = [runtime.ratios(rows)[0] for rows in cells]
            assert len(values) == 27
            print(tool, a, b,
                  f"{median(values):.6f} {min(values):.6f} {max(values):.6f}",
                  sum(r <= 1.10 for r in values),
                  *(max(r[i] for rows in cells for r in rows) for i in (3, 4)))
    gates = {(cc, m): gate(groups, cc, m) for cc in runtime.TOOLCHAINS for m in B4}
    noise = 0
    for key, rows in sorted(groups.items()):
        if key[-2:] == ("c", "c") and not 0.95 <= (ratio := runtime.ratios(rows)[0]) <= 1.05:
            print("noise", *key, f"{ratio:.6f}")
            noise += 1
    print("noise", noise, "/54")
    builds = runtime.read(root / "builds.csv")
    print("tool mode median_build_ms object_B ELF_B symbol_B address")
    for tool in runtime.TOOLCHAINS:
        for mode in MODES:
            rows = [r for r in builds if r["mode"] == mode and r["tool"] == tool]
            elapsed = median(int(r["ns"]) for r in rows) / 1e6
            print(tool, mode, f"{elapsed:.3f}",
                  *(rows[0][k] for k in ("object_bytes", "size", "symbol_bytes", "address")))
    if verbose:
        print("task tool order A B ns_A ns_B B/A [Q1,Q3] AB BA first second peak_A_KiB peak_B_KiB")
        for key, rows in sorted(groups.items()):
            details(key, rows, study.cases[key[0]].samples[key[2]][2])
    return gates["gcc", "owner"]
